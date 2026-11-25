"""D3 回归：worker 出厂入口必须能独立注册完整模型并处理真实作业。

QA 现场：`python -m app.workers.campaign_worker --once` 在第一个真实作业
flush 时炸 `NoReferencedTableError: campaigns.tenant_id -> message_templates`，
因为 worker 进程只注册了 47 张表（app.main 是 83）。所有既有用例都在 app.main
已导入的进程内跑，所以漏掉了；这里用真子进程兜住。
"""

import os
import subprocess
import sys
from pathlib import Path

from tests.integration.campaigns.conftest import ORIGIN

SERVICE_ROOT = Path(__file__).resolve().parents[3]


def _worker_env() -> dict[str, str]:
    assert os.environ.get("DATABASE_URL"), "本用例需要 DATABASE_URL"
    return {
        **os.environ,
        "SECRET_KEY": os.environ.get("SECRET_KEY") or "test-signing-secret",
        "PYTHONPATH": str(SERVICE_ROOT),
    }


def _run_worker_once() -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "app.workers.campaign_worker", "--once"],
        cwd=SERVICE_ROOT,
        env=_worker_env(),
        capture_output=True,
        text=True,
        timeout=180,
    )


def _headers(actor, *, key=None, version=None):
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        headers["Idempotency-Key"] = key
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def test_worker_entry_processes_a_real_job_in_a_child_process(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = client.post(
        "/api/v1/campaigns",
        json={
            "name": "Worker entry regression",
            "connection_id": campaign_setup["connection_id"],
            "message_template_id": campaign_setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {
                    "source": "recipient.display_name",
                    "fallback": "customer",
                }
            },
            "recipient_filter": {"tags": ["vip", "lead"]},
        },
        headers=_headers(editor, key="worker-entry-create"),
    )
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]

    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key="worker-entry-validate",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202, queued.text

    result = _run_worker_once()
    # QA 的现场就是这里：进程在第一个真实作业的 flush 直接非 0/崩溃。
    assert result.returncode == 0, (result.stdout, result.stderr)

    job = client.get(queued.json()["data"]["status_url"], headers=ORIGIN)
    assert job.status_code == 200, job.text
    assert job.json()["data"]["status"] == "succeeded"


def test_worker_entry_alone_registers_every_table(tmp_path):
    script = tmp_path / "probe.py"
    script.write_text(
        "from app import db\n"
        "import app.workers.campaign_worker  # noqa: F401\n"
        "worker_only = set(db.Base.metadata.tables)\n"
        "import app.main  # noqa: F401\n"
        "full = set(db.Base.metadata.tables)\n"
        "print(len(worker_only))\n"
        "print(len(full))\n"
        "print(sorted(full - worker_only))\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=SERVICE_ROOT,
        env=_worker_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    worker_only, full, missing = result.stdout.strip().splitlines()
    assert int(worker_only) == int(full), missing
    assert missing == "[]"
