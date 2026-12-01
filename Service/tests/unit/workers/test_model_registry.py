"""守卫：worker 入口必须与 `app.main` 注册同一套 ORM 表。"""

import os
import subprocess
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]

_SNIPPET = """
import sys
exec(sys.argv[1])
from app import db
print("\\n".join(sorted(db.Base.metadata.tables)))
"""


def _tables(prelude: str) -> set[str]:
    environment = {**os.environ, "PYTHONPATH": str(SERVICE_ROOT)}
    result = subprocess.run(
        [sys.executable, "-c", _SNIPPET, prelude],
        cwd=SERVICE_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def test_worker_entrypoint_registers_every_table_the_api_knows():
    api_tables = _tables("import app.main  # noqa: F401")
    worker_tables = _tables("import app.workers.campaign_worker  # noqa: F401")

    assert api_tables, "app.main 没有注册任何表，守卫本身失效"
    missing = sorted(api_tables - worker_tables)
    # 少一张就红：worker 进程只注册自己的 models 时，首个 flush 会因复合外键目标
    # 缺失抛 NoReferencedTableError（campaigns -> message_templates）。
    assert worker_tables == api_tables, f"worker 入口缺表: {missing[:10]}"


def test_models_registry_matches_api_tables():
    """registry 是唯一导入清单：必须与 `app.main` 注册同一套表（含 translations）。"""

    api_tables = _tables("import app.main  # noqa: F401")
    registry_tables = _tables("import app.models_registry  # noqa: F401")

    assert registry_tables, "models_registry 没有注册任何表，守卫本身失效"
    # 最小回归：translations 曾经漏注册，alembic check 会把 translation_jobs
    # 误判成「库里多出来的表」并 exit 255。
    assert "translation_jobs" in registry_tables
    missing = sorted(api_tables - registry_tables)
    assert registry_tables == api_tables, f"models_registry 缺表: {missing[:10]}"
