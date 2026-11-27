#!/usr/bin/env bash
# sha_facts.sh <tip> [base]
#
# 一条命令说清「这笔到底是什么」——把 2026-11-28 夜里踩过四次的坑一次堵掉：
#   §103 混 v4/v5 基准、§105 把「当前值」钉成常数、§108 拿当前 main 当 tip 的基准相减、
#   §109 merge-tree 的 SHA 没绑 base（同一个 tip 对两个 base 给出两个都对的结果）。
#
# 输出五段，全部只读，不建库、不写仓库、零 --force：
#   ① tip 与 tip^ 的完整 40 位
#   ② tip^..tip 的 numstat（**对父比，不对 main 比**）+ 四个产品面前缀的行数合计
#      → 四个前缀都为 0 时直接打「test-only 口径：产品面 0 行」
#   ③ merge-base --is-ancestor tip base 的 yes/no（是祖先就不该合）
#   ④ merge-tree --write-tree base tip 的 SHA，**同一行带 base 的完整 SHA**
#   ⑤ 工作树 dirty 计数（排除 .venv / node_modules 软链）
#
# 参数：tip 必须是 40 位十六进制（短 SHA 一律拒绝——短 SHA 在多分支仓库里会歧义）。
#       base 省略时用 main，并在输出第一行标记「默认 main」。
#
# 退出码：0 = 输出完成；2 = 参数不合法（非 40 位 / 仓库外 / 取不到对象）。
set -uo pipefail

usage() { sed -n '2,25p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2; }

nexit=2
fail() { printf 'sha_facts: %s\n' "$1" >&2; exit "$nexit"; }

for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    --force|-f) fail "不接受 --force/-f：本脚本纯只读" ;;
    -*) fail "未知参数：$arg" ;;
  esac
done

[ $# -ge 1 ] || { usage; fail "缺 tip（需要 40 位十六进制）"; }
TIP_ARG="$1"
BASE_ARG="${2:-}"

is_sha40() { printf '%s' "$1" | grep -Eq '^[0-9a-f]{40}$'; }

is_sha40 "$TIP_ARG" || fail "tip 不是 40 位十六进制：$TIP_ARG"
TIP="$(git rev-parse --verify -q "${TIP_ARG}^{commit}" 2>/dev/null)" \
  || fail "tip 不是本仓库的提交：$TIP_ARG"
[ "$TIP" = "$TIP_ARG" ] || fail "tip 解析后与原值不一致（$TIP_ARG → $TIP），请传完整 SHA"

BASE_DEFAULT=0
if [ -z "$BASE_ARG" ]; then
  BASE_DEFAULT=1
  BASE="$(git rev-parse --verify -q main^{commit} 2>/dev/null)" || fail "取不到 main"
else
  is_sha40 "$BASE_ARG" || fail "base 不是 40 位十六进制：$BASE_ARG"
  BASE="$(git rev-parse --verify -q "${BASE_ARG}^{commit}" 2>/dev/null)" \
    || fail "base 不是本仓库的提交：$BASE_ARG"
  [ "$BASE" = "$BASE_ARG" ] || fail "base 解析后与原值不一致，请传完整 SHA"
fi

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || fail "不在 git 仓库内"
cd "$ROOT" || fail "无法进入仓库根：$ROOT"

if [ "$BASE_DEFAULT" -eq 1 ]; then
  echo "base=$BASE（默认 main）"
else
  echo "base=$BASE"
fi
echo "tip=$TIP"

# ① 父提交
PARENT="$(git rev-parse --verify -q "${TIP}^" 2>/dev/null || true)"
if [ -n "$PARENT" ]; then
  echo "tip^=$PARENT"
else
  echo "tip^=（无父提交：根提交）"
fi

# ② numstat：默认对父比
echo "── diff tip^..tip（判 test-only 只认这一段，不认 main..tip）"
if [ -n "$PARENT" ]; then
  DIFF_RANGE=("$PARENT" "$TIP")
else
  DIFF_RANGE=("$TIP")
fi
git diff --numstat "${DIFF_RANGE[@]}" | awk '
  { files++; add += $1; del += $2; path = $3
    if (path ~ /^Service\/app\//)            { a_app += $1; d_app += $2 }
    else if (path ~ /^Service\/contracts\//) { a_con += $1; d_con += $2 }
    else if (path ~ /^vue\//)                 { a_vue += $1; d_vue += $2 }
    else if (path ~ /^packages\//)            { a_pkg += $1; d_pkg += $2 }
    else if (path ~ /^Service\/tests\//)       { a_tst += $1; d_tst += $2 }
    else if (path ~ /^docs\//)                 { a_doc += $1; d_doc += $2 }
    else if (path ~ /^scripts\//)              { a_scr += $1; d_scr += $2 }
    else                                      { a_oth += $1; d_oth += $2 } }
  END {
    product_add = a_app + a_con + a_vue + a_pkg
    product_del = d_app + d_con + d_vue + d_pkg
    printf "  files=%d  +%d/-%d\n", files + 0, add + 0, del + 0
    printf "  Service/app/       +%d/-%d\n", a_app + 0, d_app + 0
    printf "  Service/contracts/ +%d/-%d\n", a_con + 0, d_con + 0
    printf "  vue/               +%d/-%d\n", a_vue + 0, d_vue + 0
    printf "  packages/          +%d/-%d\n", a_pkg + 0, d_pkg + 0
    printf "  Service/tests/     +%d/-%d\n", a_tst + 0, d_tst + 0
    printf "  docs/              +%d/-%d\n", a_doc + 0, d_doc + 0
    printf "  scripts/           +%d/-%d\n", a_scr + 0, d_scr + 0
    printf "  其余               +%d/-%d\n", a_oth + 0, d_oth + 0
    if (product_add + product_del > 0)
      printf "  → 含产品面改动：四前缀合计 +%d/-%d（不是 test-only）\n", product_add, product_del
    else if (files > 0 && (a_tst + d_tst) > 0 && (a_doc + d_doc) == 0 && (a_scr + d_scr) == 0 && (a_oth + d_oth) == 0)
      printf "  → test-only：产品面 0 行，改动全部落在 Service/tests/\n"
    else
      printf "  → 产品面 0 行（但不是 test-only：还有 docs/ 或 scripts/ 等非产品改动，见上表）\n"
  }'
git diff --name-status "${DIFF_RANGE[@]}" | sed 's/^/  /'

# ③ 祖先判定
echo "── merge-base --is-ancestor"
if git merge-base --is-ancestor "$TIP" "$BASE"; then
  echo "  tip 是 base 的祖先：yes（已在历史里，不应再合）"
else
  echo "  tip 是 base 的祖先：no"
fi

# ④ 合并树：base 的完整 SHA 必须和 SHA 打在同一行
echo "── merge-tree --write-tree"
TREE_RAW="$(git merge-tree --write-tree "$BASE" "$TIP" 2>/dev/null)"
MT_EXIT=$?
TREE="$(printf '%s\n' "$TREE_RAW" | head -1)"
if [ "$MT_EXIT" -eq 0 ] && [ -n "$TREE" ]; then
  echo "  merge_tree=$TREE  base=$BASE  tip=$TIP  exit=0"
elif [ "$MT_EXIT" -eq 1 ]; then
  echo "  merge_tree=冲突  base=$BASE  tip=$TIP  exit=1（编译/合并需人工处理）"
else
  echo "  merge_tree=失败  base=$BASE  tip=$TIP  exit=$MT_EXIT"
fi

# ⑤ 工作树 dirty（排除依赖软链）
echo "── 工作树"
echo "  worktree=$ROOT"
DIRTY_LIST="$(git status --porcelain 2>/dev/null | grep -vE 'node_modules|(^|/)\.venv(/|$)' || true)"
DIRTY_COUNT="$(printf '%s' "$DIRTY_LIST" | grep -c . || true)"
echo "  dirty=$DIRTY_COUNT（已排除 .venv / node_modules 软链）"
if [ "$DIRTY_COUNT" -gt 0 ]; then
  printf '%s\n' "$DIRTY_LIST" | head -20 | sed 's/^/    /'
fi

exit 0
