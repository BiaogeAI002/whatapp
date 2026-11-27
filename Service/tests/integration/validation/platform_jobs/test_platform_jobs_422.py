"""422 负向覆盖：platform-jobs 四格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /platform-jobs                       ?status=not-a-status（Literal 枚举）
    GET  /platform-jobs/{id}                  id 非 UUID
    POST /platform-jobs/{id}/cancel           id 非 UUID（先于 If-Match 428）
    POST /platform-jobs/{id}/retry            id 非 UUID（先于 If-Match/Idempotency-Key）

四条路由都带 `dependencies=[Depends(P_SESSION)]`（platform_jobs/api.py:74/99/120/164 一带），
它只负责「没 Cookie → 401」；`_actor`/`_require_permission`/`check_csrf`/`_if_match_version`
都在 handler 体内，请求校验在它们之前。所以非法形状要带合法 P Cookie，才能落在 422 而不是
401；cancel/retry 的 428（缺 If-Match）与 400（缺/短 Idempotency-Key）也都排在 422 之后。

正向对照：列表 200；详情/取消/重试用「合法 UUID 但不存在」→ 404 RESOURCE_NOT_FOUND
（说明已过校验、进到服务层）。取消/重试需要各自权限码，用自建平台角色登录。
"""

import sys
import uuid
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from tests.integration.identity.test_platform_tenants import (  # noqa: E402
    _p_login,
    _seed_platform_role,
    _write_headers,
    seeded_platform_admin_role,
)

PASSWORD = "Passw0rd!123"
_BAD_UUID = "not-a-uuid"


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text


def test_list_platform_jobs_rejects_unknown_status(
    client, db_engine, seeded_platform_admin_role
):
    _p_login(client, "admin@synth.cn", PASSWORD)

    denied = client.get("/api/v1/platform-jobs", params={"status": "not-a-status"})
    _assert_validation(denied, "status")

    allowed = client.get("/api/v1/platform-jobs", params={"status": "pending"})
    assert allowed.status_code == 200, allowed.text


def test_platform_job_detail_rejects_non_uuid_id(
    client, db_engine, seeded_platform_admin_role
):
    _p_login(client, "admin@synth.cn", PASSWORD)

    denied = client.get(f"/api/v1/platform-jobs/{_BAD_UUID}")
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/platform-jobs/{uuid.uuid4()}")
    _assert_not_found(allowed)


def test_platform_job_cancel_rejects_non_uuid_id(
    client, db_engine, seeded_platform_admin_role
):
    # 负向与正向用同一类 actor（带 platform.jobs.cancel）：否则放宽 id 校验后，
    # 下一道门会是 handler 内的权限门（403），测到的就不是「形状校验」这一道。
    _seed_platform_role(
        db_engine, "jobs_cancel_ops", ("platform.jobs.read", "platform.jobs.cancel")
    )
    csrf = _p_login(
        client, "jobscancel@synth.cn", PASSWORD, role_code="jobs_cancel_ops"
    )

    denied = client.post(
        f"/api/v1/platform-jobs/{_BAD_UUID}/cancel",
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/platform-jobs/{uuid.uuid4()}/cancel",
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    _assert_not_found(allowed)


def test_platform_job_retry_rejects_non_uuid_id(
    client, db_engine, seeded_platform_admin_role
):
    # 同 cancel：负向与正向同一类 actor（带 platform.jobs.retry）
    _seed_platform_role(
        db_engine, "jobs_retry_ops", ("platform.jobs.read", "platform.jobs.retry")
    )
    csrf = _p_login(client, "jobsretry@synth.cn", PASSWORD, role_code="jobs_retry_ops")

    denied = client.post(
        f"/api/v1/platform-jobs/{_BAD_UUID}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"pj422-{uuid.uuid4().hex}",
        },
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/platform-jobs/{uuid.uuid4()}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"pj422-{uuid.uuid4().hex}",
        },
    )
    _assert_not_found(allowed)
