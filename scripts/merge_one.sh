#!/usr/bin/env bash
# merge_one.sh — 一次只合一个 SHA，并拒绝 120 秒内的连续合并（防批合）。
#
# 用法：bash scripts/merge_one.sh <单个 SHA>
#
# 运行位置：**必须在主检出根运行**（本仓库即 /home/biaogeai002/desktop/worker-space/whatsapp）。
#   合后六行来自 `check_negative_coverage_status.py`（可达口径）扫描**当前工作树**，
#   在 worktree 里跑扫出的是那棵树的内容，不是 main 的，六行会挂到错误的对象上；
#   而且 merge 也会落到那棵树的分支而不是 main。脚本因此先校验当前 toplevel 就是
#   `git worktree list` 的第一条（主检出根），不是就 exit 2，什么都不动。
#
#   为什么取第一行：git 把主检出固定列在 `worktree list` 的首位、linked worktree 随后
#   （git-worktree(1) 的格式约定，不是本脚本的假设）。所以这里不写死路径——主检出换目录
#   也不会误拒；换成别的取法（按 branch 名猜、比对 HEAD 等）都会在主检出切换时失效。
#
# 合并串行化与 120s 窗口的配合（2026-11-28 修正）：
#   初版是「先拿锁、再拿到锁里 sleep 等窗口」，实测把一条线的 99s 空等变成了全局阻塞
#   （持锁进程命令行：`exec 9>… && flock -n -w 5 9 … sleep 99`）。现在顺序倒过来：
#     ① 先在**锁外**算窗口，不够就在锁外 sleep 到够（等待期间锁是空的，别人能合）；
#     ② 再去拿锁：最多等 WA_MERGE_LOCK_WAIT 秒（默认 5）交接，仍拿不到就 exit 6；
#     ③ 拿到锁后**复核一次**窗口与目标状态（等锁期间别人可能刚合完，把计时清零）；
#        复核不通过就 `flock -u` 释放、回到 ① 重来，**绝不在持锁状态下 sleep**。
#   复核最多重来 WA_MERGE_MAX_ROUNDS 轮（默认 3），仍不满足则 exit 2 并说明原因。
#
# 退出码：
#   0  合并成功，且合后六行扫描两遍逐位相同
#   1  git merge 失败（冲突等），main 停在合并前或冲突态，需人工处理
#   2  拒绝执行（参数不对、不在主检出根、不在 main 上、SHA 无效/已是祖先、疑似批合、
#      复核轮次用尽）
#   3  合并成功，但合后六行扫描两遍结果不一致（数字不可信）
#   4  合并成功，但扫描跑不起来（缺脚本/缺解释器），六行记 not_run
#   6  另一条线正持有合并锁（默认 /var/tmp/wa-merge.lock），等满交接秒数仍拿不到，直接退出
#
# 例外：确需连续合并时，显式 WA_BATCH_OK=1 并说明理由；脚本会让过，但会打印提示。
#
# 可调项（只为验证用；默认值就是生产口径，不改语义）：
#   WA_MERGE_LOCK        锁文件路径，默认 /var/tmp/wa-merge.lock
#   WA_MERGE_WINDOW      防批合窗口秒数，默认 120
#   WA_MERGE_MAX_ROUNDS  拿到锁后复核不通过时的重来上限，默认 3
#   WA_MERGE_LOCK_WAIT   抢锁时最多等几秒交接，默认 5（0 = 不等，立即 exit 6）
#
# 注意 `flock -n -w 5` 不是「最多等 5 秒」：-n 会压掉 -w，实测 4ms 就失败退出
# （2026-11-28 实测：持锁进程还在，`flock -n -w 5 …` rc=1 用时 4ms）。
# 要真正的有界等待只能用 `flock -w N`，所以这里只给 -w，不写 -n。
set -u

fail() { echo "REFUSED: $*" >&2; exit 2; }

[ "$#" -eq 1 ] || fail "只接受一个 SHA（收到 $# 个参数）"
case "$1" in
  -*) fail "不接受选项：$1" ;;
esac
target="$1"

repo=$(git rev-parse --show-toplevel 2>/dev/null) || fail "不在 git 仓库里"
cd "$repo" || fail "进不去仓库根：$repo"

# 只在主检出根跑：六行扫描的是当前工作树，worktree 里的六行不属于 main。
primary_root=$(git worktree list --porcelain | sed -n '1s/^worktree //p')
[ -n "$primary_root" ] || fail "取不到主检出根（git worktree list 首条为空）"
here=$(pwd -P)
there=$(cd "$primary_root" 2>/dev/null && pwd -P) || fail "主检出根不可达：$primary_root"
if [ "$here" != "$there" ]; then
  fail "当前在『$here』，不是主检出根『$there』；闸门必须在主检出根运行，否则六行扫描的是这棵树、不属于 main"
fi

branch=$(git symbolic-ref --short -q HEAD || true)
[ "$branch" = "main" ] || fail "当前分支是『${branch:-detached}』，不是 main"
[ ! -e "$(git rev-parse --git-dir)/MERGE_HEAD" ] || fail "仓库里有未完成的 merge，先处理掉"

git rev-parse --verify --quiet "$target^{commit}" >/dev/null || fail "$target 不是可解析的 commit"
target_full=$(git rev-parse "$target^{commit}")

# 契约工件自洽闸（2026-11-30 15:00 教训）：锁、手写件、生成物、平权常量四者不一致的提交
# 不许合。`82f5606` 就是被「有验收结论、超 10 分钟」放行进来的：锁 205→208，却没重生成
# `schema.d.ts`、也没跟 `test_handwritten_422_parity` 的封存常量，main 当场 red。
# 这里查的是候选提交自己的树（git show），与工作树无关，也不建库，约 1 秒。
artifacts_check="$repo/scripts/check-contract-artifacts.py"
if [ -f "$artifacts_check" ]; then
  if ! TMPDIR=/var/tmp "${PYTHON:-python3}" "$artifacts_check" "$target_full"; then
    fail "契约工件不自洽（见上面 CONTRACT_ARTIFACTS 输出）：$target_full 不许合并；先补生成物/常量再交"
  fi
else
  echo "CONTRACT_ARTIFACTS: SKIP（缺 $artifacts_check）" >&2
fi

# 已被替换的旧 tip：动手前硬拒绝（2026-11-28 两次把作废 tip 合进 main：
#   3c3c41d 合了 bf5d6be、d3e2d0b 合了 054bc1d）。
# 不是窗口问题——队列里留着死 SHA，靠人记「只认最后确认的那个」没用，这里直接查表。
# 格式：<旧 SHA> <替换它的新 SHA>，一行一条；# 开头为注释。
obsolete_file="$repo/scripts/obsolete-tips.txt"
if [ -f "$obsolete_file" ]; then
  while IFS=' ' read -r old_sha new_sha _rest; do
    case "${old_sha:-}" in
      ''|'#'*) continue ;;
    esac
    # 前缀匹配：表里允许写短 SHA，target 已解析成 40 位全长
    case "$target_full" in
      "$old_sha"*)
        case "${new_sha:-}" in
          ''|'#'*)
            fail "$old_sha 已被替换（见 scripts/obsolete-tips.txt），正确对象以群里最后确认的 SHA 为准"
            ;;
          *)
            fail "$old_sha 已被替换，正确对象是 $new_sha（见 scripts/obsolete-tips.txt）"
            ;;
        esac
        ;;
    esac
  done < "$obsolete_file"
fi

main_sha=$(git rev-parse main)
if git merge-base --is-ancestor "$target_full" main; then
  fail "$target_full 已是 main（$main_sha）的祖先，无需合并"
fi

window="${WA_MERGE_WINDOW:-120}"
lock_path="${WA_MERGE_LOCK:-/var/tmp/wa-merge.lock}"
max_rounds="${WA_MERGE_MAX_ROUNDS:-3}"
lock_wait="${WA_MERGE_LOCK_WAIT:-5}"

# 防批合：main 最近一次 merge 距今不足 window 秒，默认拒绝。
# 基准必须是「最近一次 merge」而不是 main 的最新提交：台账/文档笔落进 main 都是普通提交，
# 按最新提交判会让计时清零，形成「合一支 → 提交台账 → 立刻再合一支」的后门。
last_merge_age() {   # 打印距最近一次 merge 的秒数；main 上还没有 merge 提交则打印 -1
  local last_ct
  last_ct=$(git log --merges -1 --format='%ct' main)
  if [ -z "$last_ct" ]; then printf '%s\n' -1; else printf '%s\n' "$(( $(date +%s) - last_ct ))"; fi
}

# ① 锁外等窗口：不足就 sleep 到够，期间不持锁，别人仍能合。
wait_outside_lock() {
  local age need
  age=$(last_merge_age)
  [ "$age" -ge 0 ] || return 0
  need=$((window - age))
  [ "$need" -le 0 ] && return 0
  if [ "${WA_BATCH_OK:-0}" = "1" ]; then
    echo "WARN: main 最近一次 merge 在 ${age}s 前；WA_BATCH_OK=1 已放行（请群里说明理由）" >&2
    return 0
  fi
  echo "main 最近一次 merge 在 ${age}s 前（窗口 ${window}s），锁外等 ${need}s（等待期间不持锁）" >&2
  sleep "$need"
}

exec 9>"$lock_path" || { echo "REFUSED: 打不开合并锁 $lock_path" >&2; exit 6; }
round=0
while :; do
  round=$((round + 1))
  if [ "$round" -gt "$max_rounds" ]; then
    fail "连续 ${max_rounds} 轮复核都没拿到满 ${window}s 窗口（另一条线在持续合并），本次不合并"
  fi
  wait_outside_lock

  # ② 拿锁：最多等 lock_wait 秒交接（给刚释放的锁留机会），仍拿不到就 exit 6。
  #    这里不能写 -n：-n 会压掉 -w，变成「立即失败」，5 秒交接从来没生效过。
  if ! flock -w "$lock_wait" 9; then
    echo "REFUSED: 另一条线正在合并（$lock_path），本次不排队" >&2
    exit 6
  fi

  # ③ 拿到锁后复核：等锁期间别人可能刚合完（窗口被清零）或 main 被推进。
  age=$(last_merge_age)
  if [ "$age" -ge 0 ] && [ "$age" -lt "$window" ] && [ "${WA_BATCH_OK:-0}" != "1" ]; then
    echo "拿到锁后复核：merge 距今仅 ${age}s（窗口 ${window}s），释放锁重来（不持锁空等）" >&2
    flock -u 9
    continue
  fi
  if [ -e "$(git rev-parse --git-dir)/MERGE_HEAD" ]; then
    flock -u 9
    fail "拿到锁后发现仓库里有未完成的 merge（等锁期间别人留下的），先处理掉"
  fi
  if git merge-base --is-ancestor "$target_full" main; then
    flock -u 9
    fail "$target_full 已是 main 的祖先（等锁期间已被别的线合入），无需合并"
  fi
  break
done

merge_msg="merge: $target_full"
# 给 .git/hooks/pre-merge-commit 用的通行证：只有从本脚本发起的合并才带这个变量。
# 裸敲 `git merge` 看不到它，会被 hook 直接拒绝（2026-11-28 的 9c4cb35 就是裸 merge 进来的）。
export WA_GATE=1
if ! git merge --no-ff -m "$merge_msg" "$target_full"; then
  echo "MERGE_FAILED: $target_full（分支仍是 main，见上面的 git 输出）" >&2
  exit 1
fi
merged=$(git rev-parse HEAD)
echo "MERGED: $merged (from $target_full)"

scan="$repo/scripts/check_negative_coverage_status.py"
py=${PYTHON:-python3}
if [ ! -f "$scan" ]; then
  echo "SCAN_NOT_RUN: 缺 $scan" >&2
  exit 4
fi
out1=$(TMPDIR=/var/tmp "$py" "$scan" 2>&1); rc1=$?
out2=$(TMPDIR=/var/tmp "$py" "$scan" 2>&1); rc2=$?
if [ "$rc1" -ne 0 ] || [ "$rc2" -ne 0 ]; then
  echo "SCAN_NOT_RUN: 扫描退出码 $rc1/$rc2" >&2
  printf '%s\n' "$out1" | tail -5 >&2
  exit 4
fi
if [ "$out1" != "$out2" ]; then
  echo "SCAN_UNSTABLE: 两遍结果不一致，数字不可信" >&2
  diff <(printf '%s\n' "$out1") <(printf '%s\n' "$out2") >&2 || true
  exit 3
fi
echo "SCAN: 两遍逐位相同"
printf '%s\n' "$out1" | grep -E '^[[:space:]]*(401|403|404|409|422|428)[[:space:]]' || {
  echo "SCAN_NOT_RUN: 输出里没有六行状态码表" >&2
  exit 4
}
