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
# 退出码：
#   0  合并成功，且合后六行扫描两遍逐位相同
#   1  git merge 失败（冲突等），main 停在合并前或冲突态，需人工处理
#   2  拒绝执行（参数不对、不在主检出根、不在 main 上、SHA 无效/已是祖先、疑似批合）
#   3  合并成功，但合后六行扫描两遍结果不一致（数字不可信）
#   4  合并成功，但扫描跑不起来（缺脚本/缺解释器），六行记 not_run
#   6  另一条线正持有合并锁（/var/tmp/wa-merge.lock），本次不排队、直接退出
#
# 例外：确需连续合并时，显式 WA_BATCH_OK=1 并说明理由；脚本会让过，但会打印提示。
set -u

fail() { echo "REFUSED: $*" >&2; exit 2; }

[ "$#" -eq 1 ] || fail "只接受一个 SHA（收到 $# 个参数）"
case "$1" in
  -*) fail "不接受选项：$1" ;;
esac
target="$1"

repo=$(git rev-parse --show-toplevel 2>/dev/null) || fail "不在 git 仓库里"
cd "$repo" || fail "进不去仓库根：$repo"

# 合并串行化：同一时刻只允许一条线在合并（2026-11-28 两条线互踩 120s 窗口后加的护栏）。
# 拿不到锁立即 exit 6，不 sleep 等锁——等锁会把别的线堵在 120s 窗口外，也违反“一次只合一支”。
# 使用 -n -w 5：非阻塞优先，最多再等 5s 让刚释放的锁有机会交接。
exec 9>/var/tmp/wa-merge.lock || { echo "REFUSED: 打不开合并锁 /var/tmp/wa-merge.lock" >&2; exit 6; }
if ! flock -n -w 5 9; then
  echo "REFUSED: 另一条线正在合并（/var/tmp/wa-merge.lock），本次不排队" >&2
  exit 6
fi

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
main_sha=$(git rev-parse main)
if git merge-base --is-ancestor "$target_full" main; then
  fail "$target_full 已是 main（$main_sha）的祖先，无需合并"
fi

# 防批合：main 最近一次 merge 距今不足 120 秒，默认拒绝。
# 基准必须是「最近一次 merge」而不是 main 的最新提交：台账/文档笔落进 main 都是普通提交，
# 按最新提交判会让计时清零，形成「合一支 → 提交台账 → 立刻再合一支」的后门。
last_merge_ct=$(git log --merges -1 --format='%ct' main)
if [ -n "$last_merge_ct" ]; then
  now=$(date +%s)
  age=$((now - last_merge_ct))
  if [ "$age" -lt 120 ]; then
    if [ "${WA_BATCH_OK:-0}" = "1" ]; then
      echo "WARN: main 最近一次 merge 在 ${age}s 前；WA_BATCH_OK=1 已放行（请群里说明理由）" >&2
    else
      echo "main 最近一次 merge 在 ${age}s 前（阈值 120s）" >&2
      fail "疑似批合；如确需连续合并请显式设 WA_BATCH_OK=1 并在群里说明理由"
    fi
  fi
fi

merge_msg="merge: $target_full"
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
