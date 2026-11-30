#!/usr/bin/env bash
# remove_worktree.sh <worktree 路径> —— 删 worktree 的硬门禁，四条前置任一不满足就 exit 1。
#
# 为什么要有这个脚本：2026-11-27/28 夜间出现过「扫出 cwd 命中仍 remove」和
# 「把正在跑 vitest 的目录删掉、那一轮跑数作废」两起事故，都是文字规则没拦住。
# 这里把四条判据写成可执行的拒绝条件：
#   ① 非依赖 dirty 为 0（依赖 = node_modules / Service/.venv，随目录删）
#   ② 没有进程的 /proc/<pid>/cwd 落在该目录内（命中 0）
#   ③ 路径已登记在 main 的旧册或新册，或 HEAD 是 main 祖先且作者点名
#   ④ 不接受 --force（传了直接拒绝，不做任何事）
# 通过后只做 `git worktree remove <全名>` + `git worktree prune`，不删任何 ref。
set -uo pipefail
REPO="${WA_REPO:-/home/biaogeai002/desktop/worker-space/whatsapp}"
ARCHIVE_PATH="docs/delivery/BRANCH-ARCHIVE.md"

fail() { printf 'REFUSED: %s\n' "$1" >&2; exit 1; }

[ $# -ge 1 ] || fail "用法: remove_worktree.sh <worktree 路径>（不接受 --force）"
target="$1"
shift || true
for arg in "$@" "$target"; do
  case "$arg" in
    --force|-f) fail "不接受 --force/-f：本脚本只允许在四条前置全过时删除" ;;
  esac
done

[ -d "$target" ] || fail "目录不存在：$target"
real="$(realpath -e "$target")" || fail "无法解析真实路径：$target"
case "$real" in
  /var/tmp/*|*/worktrees/*) ;;
  *) fail "路径不在允许范围（/var/tmp/* 或 */worktrees/*）：$real" ;;
esac
[ "$real" != "$(realpath -e "$REPO")" ] || fail "拒绝：这是共享检出 $real"

worktree_list="$(git -C "$REPO" worktree list --porcelain)" \
  || fail "无法读取 worktree 列表：$REPO"
listed=no
while IFS= read -r line; do
  line="${line%$'\r'}"
  if [ "$line" = "worktree $real" ]; then listed=yes; break; fi
done <<< "$worktree_list"
[ "$listed" = yes ] || fail "不是已登记的 worktree：$real"

echo "== $real"
head_sha="$(git -C "$real" rev-parse HEAD 2>/dev/null)" || fail "取不到 HEAD：$real"
REAL_ORIG="$real"   # remove 之后目录消失
# ref 必须在 remove 之前读：删完目录就取不到了（2026-11-28 实测踩到，B 案例误报 detached）
own_ref="$(git -C "$real" symbolic-ref -q HEAD 2>/dev/null || true)"   # 全名 refs/heads/...，reflog 路径要用它

# ① 非依赖 dirty
nondep="$(git -C "$real" status --porcelain 2>/dev/null \
  | awk '{print $0}' \
  | grep -v -E 'node_modules|(^|/)\.venv(/|$)' || true)"
if [ -n "$nondep" ]; then
  printf '%s\n' "$nondep" | sed 's/^/    /' >&2
  fail "前置① 非依赖 dirty 不为 0（上面是剩余项）"
fi
echo "   ① 非依赖 dirty = 0"

# ② cwd 命中
hits=0; self=$$
while IFS= read -r pid; do
  [ "$pid" = "$self" ] && continue
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null)" || continue
  case "$cwd" in
    "$real"|"$real"/*) hits=$((hits+1))
      printf '    PID %s  cwd=%s\n' "$pid" "$cwd" >&2 ;;
  esac
done < <(ls /proc | grep -E '^[0-9]+$')
[ "$hits" -eq 0 ] || fail "前置② /proc/*/cwd 命中 $hits（要 0；上面是占用者）"
echo "   ② /proc/*/cwd 命中 = 0"

# ③ HEAD 是 main 祖先 或 已登记可删
# 2026-11-28 改：单独「祖先=yes」不足以放行——新建但未提交的树 dirty=0 / cwd=0 / HEAD==main，
# 三条判据全过，与「合完没自清」形态完全一样，脚本 ④ 会照删正在写的树（已实际发生一次）。
# 现在只留两条通路：① 已登记进 main 的旧册或新册；② 作者本人在自己回合点名
# （WA_AUTHOR_APPROVED=1）。未登记又没点名的一律拒绝，即使它看起来像空壳。
ancestor=no
git -C "$REPO" merge-base --is-ancestor "$head_sha" main && ancestor=yes
registered=no
register_path="docs/delivery/WORKTREE-REGISTER.md"
for ledger in "$ARCHIVE_PATH" "$register_path"; do
  git -C "$REPO" cat-file -e "main:$ledger" 2>/dev/null || continue
  # 不能用 `git show | grep -q`：grep -q 一命中就退出，git show 会吃 SIGPIPE 返回 141，
  # 在 `set -o pipefail` 下整条管道判失败 → 已登记的树被误判「未登记」。
  # BRANCH-ARCHIVE.md 长到 2800+ 行后这个假拒绝变成了必现（2026-11-28 实测 PIPESTATUS=141 0）。
  archive_text="$(git -C "$REPO" cat-file blob "main:$ledger")" || fail "无法读取 main:$ledger"
  # 按行精确比对（不是子串）：子串会把已登记的 `/var/tmp/x-OLD` 误判成目标 `/var/tmp/x`，
  # 方向是「误放」，比误拒更危险。here-string 不产生管道，SIGPIPE 问题不会回来。
  while IFS= read -r line; do
    line="${line%$'\r'}"
    if [ "$line" = "$real" ]; then registered=yes; break; fi
  done <<< "$archive_text"
  [ "$registered" = yes ] && break
done
author_approved="${WA_AUTHOR_APPROVED:-0}"
if [ "$registered" != yes ]; then
  if [ "$ancestor" != yes ]; then
    fail "前置③ HEAD ${head_sha:0:12} 不是 main 祖先，且该路径未登记在 main:$ARCHIVE_PATH 或 main:$register_path"
  fi
  if [ "$author_approved" != 1 ]; then
    fail "前置③ 该路径未登记在 main:$ARCHIVE_PATH 或 main:$register_path，且未由作者点名（WA_AUTHOR_APPROVED=1）：祖先=yes 不再单独放行，避免误删刚建未提交的树"
  fi
fi
echo "   ③ HEAD ${head_sha:0:12} 是 main 祖先=${ancestor} / 已登记=${registered} / 作者点名=${author_approved}"

# ③b 解链依赖软链（G12，2026-11-28 实测踩了 5 次）：
#   ① 判据把 node_modules / Service/.venv 当「依赖」放过，但 `git worktree remove`
#   不认这个豁免，遇到未跟踪软链就报「包含修改或未跟踪的文件」——人只能手工解链再重跑。
#   这里只处理**未跟踪的符号链接**（git status 的 `??` 项），且必须同时满足：
#     - 它确实是指向共享检出的软链（realpath 落在 $REPO 内）；
#     - 目标仍然存在（目标不在就停，绝不解链）。
#   链接以外的任何文件都不删；已跟踪的软链不动（那是仓库内容）。
linked=0
skipped=0
while IFS= read -r entry; do
  [ -n "$entry" ] || continue
  full="$real/$entry"
  if [ ! -L "$full" ]; then
    skipped=$((skipped + 1))
    continue
  fi
  tgt="$(realpath -e "$full" 2>/dev/null || true)"
  if [ -z "$tgt" ]; then
    fail "拒绝：未跟踪软链 $entry 无法解析（目标不存在或不可达），未做任何删除"
  fi
  case "$tgt" in
    "$REPO"/*) ;;
    *) fail "拒绝：未跟踪软链 $entry 指向共享检出之外（$tgt），未做任何删除" ;;
  esac
  [ -e "$tgt" ] || fail "拒绝：依赖软链 $entry 的目标不存在（$tgt），未做任何删除"
  unlink "$full" || fail "解链失败：$full"
  linked=$((linked + 1))
done < <(git -C "$real" status --porcelain -uall | awk '$1=="??"{sub(/^[^ ]+ +/,"");print}')
echo "   ③b 解链依赖软链 = $linked 个（目标全部存在；未跟踪的非软链项 $skipped 个，未动）"

# ④ 零 --force（前面已拦，这里再确认命令本身不带）
cmd=(git -C "$REPO" worktree remove "$real")
case "${cmd[*]}" in *--force*) fail "内部错误：命令里出现 --force" ;; esac

if ! out="$("${cmd[@]}" 2>&1)"; then
  printf '%s\n' "$out" >&2
  fail "git worktree remove 失败（未使用 --force）"
fi
git -C "$REPO" worktree prune
[ -d "$real" ] && fail "remove 返回成功但目录仍在：$real"
echo "   ④ remove_exit=0（零 --force）、prune_exit=0、目录 GONE"

# ⑤ 把「本树所在 ref」和「同 SHA 的其它 ref」从仓库读出来打印——回执里的名字不能靠人复述。
#    2026-11-28 的假报告：人复述 ref 名写错一个连字符，grep 假名返回空被当成「指针被删」。
common_dir="$(git -C "$REPO" rev-parse --git-common-dir)"
case "$common_dir" in /*) ;; *) common_dir="$REPO/$common_dir" ;; esac
if [ -n "$own_ref" ]; then
  logpath="$common_dir/logs/$own_ref"
  if [ -e "$logpath" ]; then logstate="存在"; else logstate="不存在"; fi
  echo "   ⑤ 本树所在 ref = ${own_ref#refs/heads/}  reflog=${logstate}"
else
  echo "   ⑤ 本树所在 ref = （detached HEAD，内容只靠对象库可达性）"
fi
others="$(git -C "$REPO" for-each-ref --points-at "$head_sha" --format='%(refname)' refs/heads | sed 's|^refs/heads/||' | tr '\n' ' ')"
if [ -n "$others" ]; then
  echo "   ⑤ 同 SHA 的 ref（注意：不一定属于本树）= ${others% }"
fi
printf 'REMOVED: %s (HEAD %s)\n' "$real" "${head_sha:0:12}"
