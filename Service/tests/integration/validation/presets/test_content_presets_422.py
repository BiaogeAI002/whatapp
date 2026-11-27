"""422 负向覆盖：内容预设三格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET    /content-presets          ?limit=101（query 上限）
    GET    /content-presets/{id}     id 非 UUID
    DELETE /content-presets/{id}     id 非 UUID

三条路由都带 `dependencies=[Depends(M_SESSION)]`（content_presets/api.py:46/76/116 一带），
它只负责「没 Cookie → 401」；成员上下文与 CSRF 在 handler 内，请求校验排在它们之前。

正向对照：列表 200；创建后详情 200、删除 204（同一会话、同一租户）。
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
# 预设面挂 campaigns.edit 权限（content_presets/api.py:_member_context）；
# 负向与正向用同一类 actor，RED 才只反映形状门。
_CODES = ("campaigns.edit",)


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_preset(client, csrf: str) -> dict:
    created = client.post(
        "/api/v1/content-presets",
        json={
            "name": f"preset-{uuid.uuid4().hex[:8]}",
            "body": "你好 {{name}}",
            "locale": "zh-CN",
            "variable_keys": ["name"],
        },
        headers=_write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_presets_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES)

    denied = client.get("/api/v1/content-presets", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/content-presets", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text


def test_preset_detail_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES
    )
    preset = _create_preset(client, csrf)

    denied = client.get(f"/api/v1/content-presets/{_BAD_UUID}")
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/content-presets/{preset['id']}")
    assert allowed.status_code == 200, allowed.text


def test_preset_delete_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES
    )
    preset = _create_preset(client, csrf)

    denied = client.delete(
        f"/api/v1/content-presets/{_BAD_UUID}", headers=_write_headers(csrf)
    )
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/content-presets/{preset['id']}", headers=_write_headers(csrf)
    )
    assert allowed.status_code == 204, allowed.text
