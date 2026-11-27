"""422 负向覆盖：M 面导出两格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /exports/{id}                     id 非 UUID
    POST /exports/{id}/download-tickets    id 非 UUID

两条路由都带 `dependencies=[Depends(M_SESSION)]`（exports/api.py:77/91），它只负责
「没 Cookie → 401」；`_guard`（`_actor` + 变更时 `check_csrf`）在 handler 体内，
路径校验排在它之前。所以负向用普通成员会话（无需导出相关权限码）即可。

正向对照：「合法 UUID 但不存在」→ 404（已过校验、进服务层）。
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


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text


def test_export_detail_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=())

    denied = client.get(f"/api/v1/exports/{_BAD_UUID}")
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/exports/{uuid.uuid4()}")
    _assert_not_found(allowed)


def test_export_download_ticket_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=()
    )

    # 负向也带齐 Origin/CSRF：否则放宽 id 校验后 RED 会先撞 CSRF 门（403），
    # 测到的就不是形状门。
    denied = client.post(
        f"/api/v1/exports/{_BAD_UUID}/download-tickets",
        headers=_write_headers(csrf),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/exports/{uuid.uuid4()}/download-tickets",
        headers=_write_headers(csrf),
    )
    _assert_not_found(allowed)
