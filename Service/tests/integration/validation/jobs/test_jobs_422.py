"""422 负向覆盖：M 面作业三格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /jobs/{job_id}          job_id 非 UUID
    POST /jobs/{job_id}/cancel   job_id 非 UUID（先于 If-Match 428）
    POST /jobs/{job_id}/retry    job_id 非 UUID（先于 If-Match 428 / Idempotency-Key 400）

三条路由都带 `dependencies=[Depends(M_SESSION)]`（identity/api.py:872/907/956 一带），
它只负责「没 Cookie → 401」；`_actor`/`_require_permission`/`check_csrf`/`_if_match_version`
都在 handler 体内，请求校验排在它们之前。所以负向与正向必须用同一类 actor（带
jobs.read / jobs.cancel / jobs.retry 权限），否则放宽 id 校验后 RED 会先撞权限门（403），
测到的就不是形状门。

正向对照：「合法 UUID 但不存在」→ 404 RESOURCE_NOT_FOUND（已过校验、进服务层）。
"""

import sys
import uuid
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from tests.integration.identity.test_platform_tenants import (  # noqa: E402
    _m_login,
    _write_headers,
)

_BAD_UUID = "not-a-uuid"
_JOB_CODES = ("jobs.read", "jobs.cancel", "jobs.retry")


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text


def test_job_detail_rejects_non_uuid_job_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_JOB_CODES
    )

    denied = client.get(f"/api/v1/jobs/{_BAD_UUID}")
    _assert_validation(denied, "job_id")

    allowed = client.get(f"/api/v1/jobs/{uuid.uuid4()}")
    _assert_not_found(allowed)


def test_job_cancel_rejects_non_uuid_job_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_JOB_CODES
    )

    denied = client.post(
        f"/api/v1/jobs/{_BAD_UUID}/cancel",
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    _assert_validation(denied, "job_id")

    allowed = client.post(
        f"/api/v1/jobs/{uuid.uuid4()}/cancel",
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    _assert_not_found(allowed)


def test_job_retry_rejects_non_uuid_job_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_JOB_CODES
    )

    denied = client.post(
        f"/api/v1/jobs/{_BAD_UUID}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"job422-{uuid.uuid4().hex}",
        },
    )
    _assert_validation(denied, "job_id")

    allowed = client.post(
        f"/api/v1/jobs/{uuid.uuid4()}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"job422-{uuid.uuid4().hex}",
        },
    )
    _assert_not_found(allowed)
