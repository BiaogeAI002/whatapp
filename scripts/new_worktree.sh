#!/usr/bin/env bash
# new_worktree.sh <名字> [基点，默认 main] —— 建 worktree 的唯一入口，禁止再直接手敲 `git worktree add`。
#
# 为什么要这个脚本：2026-11-28 夜间「树套娃」发生了 5 次（其中一次是我自己的）。
# 根因不是手滑，而是 `git worktree add <路径>` 的落点取决于**调用者当时的 cwd**：
# 在某个 worktree 里调用，新树就建进那棵树内部，基点也变成那棵树的 HEAD，
# 于是 `git worktree list` 里多出一层嵌套，`remove_worktree.sh` 的路径范围判断跟着出错。
# 文字规则「建树前先 pwd」今晚已经被证明不生效——软提醒不是约束，可执行的判据才是。
#
# 本脚本把根目录解析写进代码，调用者当前站在哪个目录都无所谓：
#   根 = `git worktree list --porcelain` 的第一条（主检出）
# 落点固定为 <根>/.agents/worktrees/<名字>（`.gitignore:30 /.agents/` 覆盖，不污染 status）。
#
# 只用 `git worktree add`：不 checkout 共享检出、不改任何已有分支指针、不动别人的树。
set -uo pipefail

fail() { printf 'REFUSED: %s\n' "$1" >&2; exit 1; }

[ $# -ge 1 ] || fail "用法: new_worktree.sh <名字> [基点，默认 main]（不接受其它参数）"
name="$1"; base="${2:-main}"
[ $# -le 2 ] || fail "参数过多：只接受 <名字> [基点]"

case "$name" in
  '') fail "名字为空" ;;
  -*) fail "名字不能以 - 开头：$name" ;;
  */*) fail "名字不能含 /（只写名字，路径由脚本拼）：$name" ;;
  *..*) fail "名字不能含 ..：$name" ;;
  *[[:space:]]*) fail "名字不能含空白：$name" ;;
esac
case "$base" in
  -*) fail "基点不能以 - 开头：$base" ;;
esac

# ① 取主检出根——与调用者 cwd 无关，这是本脚本存在的全部理由
root="$(git worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')" || true
[ -n "$root" ] || fail "取不到主检出根（当前目录不在任何 git 仓库里？）"
# .git 是目录才是主检出；若第一条是链接树（.git 是文件），说明连根都被套娃了，直接停
[ -d "$root/.git" ] || fail "第一条 worktree 不是主检出（$root/.git 不是目录），拒绝继续以免套娃"

target="$root/.agents/worktrees/$name"

# ② 四条前置：目标不存在、分支不存在、基点存在、根不是共享检出的子目录之外
[ -e "$target" ] && fail "目标已存在：$target"
if git -C "$root" rev-parse --verify --quiet "refs/heads/$name" >/dev/null 2>&1; then
  fail "分支已存在：refs/heads/$name（本脚本不覆盖已有分支，请换名字或不删指针）"
fi
git -C "$root" rev-parse --verify --quiet "$base^{commit}" >/dev/null 2>&1 \
  || fail "基点不存在：$base"

# ③ 建树
if ! out="$(git -C "$root" worktree add -q "$target" -b "$name" "$base" 2>&1)"; then
  printf '%s\n' "$out" >&2
  fail "git worktree add 失败（未使用 --force）"
fi

# ④ 校验落点：新树自己报的 toplevel 必须正好是目标路径，且在 worktree list 里出现
top="$(git -C "$target" rev-parse --show-toplevel 2>/dev/null)" || fail "新树建好了但读不到 toplevel：$target"
[ "$top" = "$target" ] || fail "落点异常：期望 $target，实际 $top"
git -C "$root" worktree list --porcelain | grep -qx "worktree $target" \
  || fail "校验失败：worktree list 里看不到 $target"

printf 'OK %s\n' "$target"
printf '   branch=%s  base=%s  HEAD=%s\n' "$name" "$base" "$(git -C "$target" rev-parse --short HEAD)"
printf '   下一步： cd %s\n' "$target"
