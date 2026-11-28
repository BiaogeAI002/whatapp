#!/usr/bin/env bash
# docs_check.sh [<tree>] [--no-autoreg]
#
# 文档门禁的统一入口：**文档一致性 + 台账卷校验都过、且 aq status=passed，才算跑过**。
#
# 为什么要有这个脚本（2026-11-28，运维Ops）：
#   仓库里其实有两条 docs-check，结论不可互换（见 BRANCH-ARCHIVE.md §90）：
#     ① `make docs-check` = python3 scripts/check_documentation_consistency.py
#        查相对链接 / JSON / F·T 编号 / traceability 路径；输出里**没有 status 字段**，
#        未注册的 worktree 里也能出真结果（`--root` 指到哪棵树就查哪棵）。
#     ② `node tooling/agent-quality/src/cli.mjs check --registry … --cwd .`
#        内置检查，输出带 `status`；在**未注册**的独立树里返回
#        `{"status":"not_run","reason":"Project is not registered."}` 而**退出码仍是 0**——
#        "没跑成"看起来像"跑过了"。这是假绿，和"两侧集合都为空也算通过"同一类。
#   脚本把 ①② 都跑一遍，并把 ② 的 `status` 当硬门禁：不是 `passed` 就 exit 1。
#
# 任意 worktree 都能拿到真结果的做法：
#   ② 需要树在 `projects.candidate.json` 里注册。本脚本发现当前树不是注册的那棵时，
#   会在**仓外临时目录**生成一份 registry（root 指向该树、configSha256 取该树实际值），
#   因此不需要改仓库里的注册表、也不需要人在共享检出里跑。
#   `--no-autoreg` 关掉这个兜底，用来验证"未注册树不会假绿"这条防线本身（应 exit 1）。
#
# 退出码：0 = 两条都通过；1 = 任一失败或 status != passed；2 = 无法运行（缺文件/缺 node/输出不可解析）。
set -uo pipefail

usage() {
  sed -n '2,30p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
}

RAW_TREE=""
AUTOREG=1
for arg in "$@"; do
  case "$arg" in
    --no-autoreg) AUTOREG=0 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "未知参数：$arg" >&2; usage; exit 2 ;;
    *)
      if [ -n "$RAW_TREE" ]; then echo "只接受一个目录参数" >&2; exit 2; fi
      RAW_TREE="$arg"
      ;;
  esac
done

RAW_TREE="${RAW_TREE:-$(pwd)}"
if ! TREE="$(realpath -e "$RAW_TREE" 2>/dev/null)"; then
  echo "无法解析目录：$RAW_TREE" >&2
  exit 2
fi

PY_CHECK="$TREE/scripts/check_documentation_consistency.py"
AQ_CLI="$TREE/tooling/agent-quality/src/cli.mjs"
REPO_REG="$TREE/tooling/agent-quality/deployment/projects.candidate.json"
for f in "$PY_CHECK" "$AQ_CLI"; do
  [ -f "$f" ] || { echo "无法运行：缺 $f" >&2; exit 2; }
done
command -v node >/dev/null 2>&1 || { echo "无法运行：node 不在 PATH" >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "无法运行：python3 不在 PATH" >&2; exit 2; }

OUT="$(mktemp -d "${TMPDIR:-/var/tmp}/docs-check-XXXXXXXX")" || { echo "无法创建临时目录" >&2; exit 2; }

echo "== docs-check tree=$TREE"
echo "   输出目录：$OUT"

# ── ① 文档一致性（等价于 make docs-check；没有 status 字段，看 errors/两个 missing 数组）
python3 "$PY_CHECK" --root "$TREE" >"$OUT/docs.json" 2>"$OUT/docs.err"
DOCS_RC=$?
python3 - "$OUT/docs.json" <<'PY'
import json, sys
path = sys.argv[1]
try:
    data = json.load(open(path, encoding="utf-8"))
except Exception as exc:  # 输出不可解析 → 交给调用方按"无法运行"处理
    print(f"   docs: 输出不可解析（{exc}）")
    raise SystemExit(3)
missing_links = data.get("missing_relative_links") or []
missing_paths = data.get("missing_traceability_paths") or []
json_errors = data.get("json_errors") or []
errors = data.get("errors") or []
print(f"   docs: markdown={data.get('markdown_files')} links={data.get('relative_markdown_links')} "
      f"trace_paths={data.get('traceability_paths_checked')} "
      f"missing_links={len(missing_links)} missing_paths={len(missing_paths)} "
      f"json_errors={len(json_errors)} errors={len(errors)}")
for item in missing_links[:10]:
    print(f"     MISSING-LINK {item}")
for item in missing_paths[:10]:
    print(f"     MISSING-PATH {item}")
for item in json_errors[:10]:
    print(f"     JSON-ERROR {item}")
for item in errors:
    print(f"     ERROR {item}")
PY
DOCS_SUM_RC=$?
if [ "$DOCS_SUM_RC" -eq 3 ]; then
  echo "无法运行：文档检查输出不可解析（见 $OUT/docs.json、$OUT/docs.err）" >&2
  exit 2
fi
DOCS_OK=0
[ "$DOCS_RC" -eq 0 ] && [ "$DOCS_SUM_RC" -eq 0 ] && DOCS_OK=1
[ "$DOCS_OK" -eq 1 ] && echo "   docs: exit 0（errors/missing 三数组为空）" \
                     || echo "   docs: FAIL（exit=$DOCS_RC）"

# ── ①.5 台账卷校验（docs/delivery/LEDGER-INDEX.md 契约第二笔，2026-11-28）
# 独立脚本 + 这里只加调用：主标题唯一（存量例外按内容精确放行）/ 索引覆盖 / 每卷字节阈值。
# 非零即 FAIL，并输出「卷校验: FAIL <原因>」；exit 2（缺索引/缺目录）同样按 FAIL 处理——
# 「没查成」不能记成「查过」，否则这条门禁又会变成假绿。
VOL_CHECK="$TREE/scripts/check_ledger_volumes.py"
VOL_OK=0
if [ ! -f "$VOL_CHECK" ]; then
  echo "   卷校验: FAIL（缺 $VOL_CHECK）"
else
  python3 "$VOL_CHECK" --root "$TREE" >"$OUT/volumes.out" 2>"$OUT/volumes.err"
  VOL_RC=$?
  sed 's/^/   /' "$OUT/volumes.out"
  [ -s "$OUT/volumes.err" ] && sed 's/^/   /' "$OUT/volumes.err"
  if [ "$VOL_RC" -eq 0 ]; then
    VOL_OK=1
    echo "   卷校验: exit 0（RESULT: PASS）"
  else
    echo "   卷校验: FAIL（exit=$VOL_RC；详见 $OUT/volumes.out）"
  fi
fi

# ── ② 内置检查（status 是硬门禁；未注册的树走仓外临时 registry）
if ! read -r REG_MODE REG_PATH < <(python3 - "$TREE" "$REPO_REG" "$OUT" "$AUTOREG" <<'PY'
import hashlib, json, os, sys

tree, repo_reg, out, autoreg = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"

def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()

real = os.path.realpath(tree)
registered_root = None
try:
    with open(repo_reg, encoding="utf-8") as handle:
        projects = json.load(handle).get("projects") or []
    if projects:
        registered_root = projects[0].get("root")
except Exception:
    registered_root = None

if registered_root and os.path.realpath(registered_root) == real:
    print("repo", repo_reg)
    raise SystemExit(0)
if not autoreg:
    print("repo", repo_reg)
    raise SystemExit(0)

config = os.path.join(real, "agent-quality.json")
if not os.path.isfile(config):
    print("missing", "")
    raise SystemExit(0)
registry = {
    "version": 1,
    "projects": [{"root": real, "config": "agent-quality.json", "configSha256": sha256(config)}],
}
target = os.path.join(out, "registry.json")
with open(target, "w", encoding="utf-8") as handle:
    json.dump(registry, handle, indent=2)
print("auto", target)
PY
); then
  echo "无法运行：生成 registry 失败" >&2
  exit 2
fi

if [ "$REG_MODE" = "missing" ] || [ ! -f "$REG_PATH" ]; then
  echo "无法运行：$TREE 缺 agent-quality.json，无法生成临时 registry" >&2
  exit 2
fi
case "$REG_MODE" in
  auto) echo "   aq: registry=auto（仓外临时，root=$TREE）" ;;
  *)    echo "   aq: registry=repo（未自动注册，未注册树会返回 not_run）" ;;
esac

node "$AQ_CLI" check --registry "$REG_PATH" --cwd "$TREE" >"$OUT/aq.json" 2>&1
AQ_RC=$?
python3 - "$OUT/aq.json" "$OUT/aq.verdict" <<'PY'
import json, sys
path, verdict_path = sys.argv[1], sys.argv[2]
try:
    data = json.load(open(path, encoding="utf-8"))
except Exception as exc:
    print(f"   aq: 输出不可解析（{exc}）")
    raise SystemExit(3)
status = data.get("status")
if status != "passed":
    print(f"   aq: status={status}  reason={data.get('reason', '')}")
else:
    print(f"   aq: status=passed")
for item in data.get("results") or []:
    line = f"     {item.get('id')}: {item.get('status')}"
    if item.get("reason"):
        line += f"（{item['reason']}）"
    print(line)
if data.get("inputDigest"):
    print(f"     inputDigest={data['inputDigest']}")
if data.get("scope"):
    print(f"     scope={data['scope']}")
with open(verdict_path, "w", encoding="utf-8") as handle:
    handle.write("passed" if status == "passed" else f"not_passed:{status}:{data.get('reason', '')}")
PY
AQ_SUM_RC=$?
if [ "$AQ_SUM_RC" -eq 3 ]; then
  echo "无法运行：内置检查输出不可解析（见 $OUT/aq.json）" >&2
  exit 2
fi
AQ_VERDICT="$(cat "$OUT/aq.verdict" 2>/dev/null || echo not_passed:unknown:)"
AQ_OK=0
[ "$AQ_RC" -eq 0 ] && [ "$AQ_VERDICT" = "passed" ] && AQ_OK=1

if [ "$DOCS_OK" -eq 1 ] && [ "$VOL_OK" -eq 1 ] && [ "$AQ_OK" -eq 1 ]; then
  echo "RESULT: PASS（docs exit 0 + 卷校验 PASS + status=passed）"
  exit 0
fi
echo "RESULT: FAIL（docs_ok=$DOCS_OK vol_ok=$VOL_OK aq_ok=$AQ_OK verdict=$AQ_VERDICT）" >&2
echo "        注意：tooling CLI 在未注册树上会 exit 0 但 status=not_run，本脚本按失败处理。" >&2
exit 1
