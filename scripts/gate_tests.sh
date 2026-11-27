#!/usr/bin/env bash
# gate_tests.sh —— 测试结构门禁：跑那些「测试文件本身写错会让结论失真」的检查。
#
# 为什么单独一个门，而不是塞进 docs_check.sh：docs_check.sh 管文档链接与 agent-quality，
# 这里管的是**测试目录结构**（重名、将来的收集冲突等）。两者失败原因完全不同，
# 混在一个退出码里，红了以后还得猜是哪一半——那正是我们今晚反复踩的「红灯不点名」。
#
# 目前只有一项：
#   ① scripts/check_duplicate_test_basenames.py —— Service/tests 下 test_*.py 的 basename 重复。
#      两个同名文件在 pytest 默认模式下会因模块名解析互相遮蔽，红不红取决于谁先被导入；
#      2026-11-28 的 validation/ 就是这么坏的（根目录与 quick_replies/ 各一份，都没有 __init__.py）。
#
# 退出码：
#   0  全部通过
#   1  有检查失败（扫描器返回 1）
#   2  检查跑不起来（扫描器返回 2：要扫的目录不存在等）
#
# 用法：bash scripts/gate_tests.sh [--verbose]
#   调用者站在哪个目录都行——所有路径都从脚本自身位置推，不看 cwd。
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/.." && pwd)"
scanner="$here/check_duplicate_test_basenames.py"

verbose=0
for arg in "$@"; do
  case "$arg" in
    --verbose|-v) verbose=1 ;;
    *) printf 'REFUSED: 不认识的参数：%s\n' "$arg" >&2; exit 2 ;;
  esac
done

[ -f "$scanner" ] || { printf 'GATE_NOT_RUN: 缺扫描器 %s\n' "$scanner" >&2; exit 2; }

py="${PYTHON:-python3}"
command -v "$py" >/dev/null 2>&1 || { printf 'GATE_NOT_RUN: 找不到解释器 %s\n' "$py" >&2; exit 2; }

printf '== ① basename 重复扫描（%s/Service/tests）\n' "$repo"
scan_args=()
[ "$verbose" = 1 ] && scan_args+=(--verbose)
out="$("$py" "$scanner" "${scan_args[@]}" 2>&1)"; rc=$?
printf '%s\n' "$out"

# 两个退出码都打出来，不合成一个：SCAN_EXIT 是扫描器的，GATE_EXIT 是本门禁的。
# 合起来以后，红了就分不清是「检查失败」还是「检查没跑起来」——那正是今晚反复踩的坑。
if [ "$rc" -eq 0 ]; then
  printf 'GATE_TESTS: PASS\n'
  printf '   SCAN_EXIT=0\n   GATE_EXIT=0\n'
  exit 0
fi
if [ "$rc" -eq 1 ]; then
  printf 'GATE_TESTS: FAIL（上面点名了重复的两处路径）\n' >&2
  printf '   SCAN_EXIT=1\n   GATE_EXIT=1\n' >&2
  exit 1
fi
printf 'GATE_TESTS: NOT_RUN（扫描没跑成，不能当通过）\n' >&2
printf '   SCAN_EXIT=%s\n   GATE_EXIT=2\n' "$rc" >&2
exit 2
