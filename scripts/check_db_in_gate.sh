#!/usr/bin/env bash
# check-db 的「取锁之后」那一段：库名断言 → alembic 三段 → pytest → 覆盖率校验。
#
# 为什么整段要收进一个入口：迁移三段与 pytest 都连真实库。若迁移留在 Makefile 里，
# 它就发生在取 wa-test 锁之前——两次经批准的运行重叠时 schema 仍可能互相撞。
# 现在只有拿到锁的那一份才会进到这个脚本，**没拿到锁时一行 alembic 都不会跑**。
#
# 调用方（Makefile 的 check-db）：
#   COV_REPORT="$(COV_REPORT)" TMPDIR=/var/tmp WA_TEST_TYPE=pytest $(WA_TEST) \
#     bash scripts/check_db_in_gate.sh
# 显式 WA_TEST_TYPE=pytest 是必须的：靠 argv 推定会判成「判不出类型」→ 两把锁都拿＝全局独占。
#
# 边界（不得写成「已并发安全」）：
#   · 这里只锁住「经 make 的这条路」。有人直接敲 `uv run alembic` / `uv run pytest` 一样绕过，
#     锁看不见它；那条路只有 wa-test 闸门与群规⑬ 挡得住。
#   · vitest 段拿的是另一把类型锁，仍可与本段并行；vitest 不连库，这是群规⑥ 的既定语义。
#
# 失败：任一步非 0 立即中止，打印停在哪一步并给出当前 alembic revision；
# wa-test 随后释放锁并以同一个退出码退出（75 = 根本没拿到锁，此时本脚本未被执行）。
# 不做自动回滚——专用 _test 库停在最后成功的 revision，重跑第一步 `upgrade head` 会收敛。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE="$ROOT/Service"
STEP="初始化"
DB_TOUCH_OK=0   # 只有库名断言通过后才置 1：错误路径不许去查一个目标不明的库
cd "$SERVICE"

_on_error() {
  local rc=$?
  echo "DB_GATE_FAIL: 停在「${STEP}」（退出码 ${rc}）" >&2
  echo "DB_GATE_FAIL: 库留在最后成功的 revision，未自动回滚；重跑本入口会从 upgrade head 收敛。" >&2
  # 只有库名断言已通过才查 revision：否则连的是目标不明的库，查它本身就是越界
  if [ "${DB_TOUCH_OK:-0}" = "1" ]; then
    uv run alembic current 2>/dev/null || true
  fi
  exit "$rc"
}
trap _on_error ERR

# 先验完两个环境变量，再碰任何连库动作：
# 绕过 make 直接跑本脚本时，缺变量必须在迁移之前拒绝，否则会先跑三段迁移再失败（=半跑）
STEP="环境变量校验（必须先于任何连库动作）"
if [ -z "${DATABASE_URL:-}" ]; then
  echo "DB_GATE_FAIL: DATABASE_URL 未设置（必须在 _test 结尾的专用库上跑）" >&2
  exit 1
fi
: "${COV_REPORT:?COV_REPORT 未传入（Makefile 应传 COV_REPORT=\"\$(COV_REPORT)\"）}"

STEP="库名断言（必须是 _test 结尾的专用 schema）"
uv run python -c 'import os; from sqlalchemy.engine import make_url; schema = make_url(os.environ["DATABASE_URL"]).database or ""; assert schema.endswith("_test"), "DATABASE_URL must target an isolated _test schema"'
DB_TOUCH_OK=1

STEP="alembic upgrade head"
uv run alembic upgrade head

STEP="alembic downgrade 91fc1cc2c8c1"
uv run alembic downgrade 91fc1cc2c8c1

STEP="alembic upgrade head（回到 head）"
uv run alembic upgrade head

STEP="pytest 全量（写本次唯一覆盖率报告）"
REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report="json:${COV_REPORT}"

STEP="覆盖率报告存在性（缺失即失败，不退回旧文件）"
if [ ! -f "$COV_REPORT" ]; then
  echo "COVERAGE: 本次报告不存在：$COV_REPORT（不退回旧文件）" >&2
  exit 1
fi

STEP="check_coverage.py（读本次写的那一份）"
uv run python scripts/check_coverage.py "$COV_REPORT"

STEP="完成"
echo "DB_GATE_DONE: 迁移三段 + pytest + 覆盖率校验全部通过（本次报告 $COV_REPORT）"
