"""复用 `tests/integration/settings/conftest.py` 的夹具（跨目录按路径加载）。

只搬 fixture 对象；`client`/`db_engine`/`make_*` 由上层 conftest 提供。
两个 fixture 标记属性都认（pytest 8 `_pytestfixturefunction`、
pytest 9 `_fixture_function_marker`）。见 `../README.md` 的两条静默坑。

另加一个本批专用 actor：**MFA 已验证、但没有 `settings.write`**。
原因：`settings.write` 在 `ADMIN_PERMISSIONS` 里，`settings/api.py:66-83` 的
`_context` 在权限门之后还会调 `require_mfa_verified`（未验证 → 403
`MFA_REQUIRED`）。若负向用零权限会话，删掉权限门后仍会被 MFA 门挡住 403，
RED 就翻不了红（假 RED 的典型形态）。这个 actor 持 `settings.read` +
`audit.read`（后者是管理类权限，登录必走 MFA 202 → 验证），因此它的会话
`mfa_verified=True` 而 `settings.write` 缺失——403 只能来自权限门。
"""

import importlib.util
import pathlib
import uuid

import pytest

_path = pathlib.Path(__file__).resolve().parent.parent.parent / "settings" / "conftest.py"
_spec = importlib.util.spec_from_file_location("_settings_conftest", _path)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

for _name, _value in vars(_module).items():
    if (
        getattr(_value, "_pytestfixturefunction", None) is not None
        or getattr(_value, "_fixture_function_marker", None) is not None
    ):
        globals()[_name] = _value


@pytest.fixture()
def mfa_actor_without_settings_write(
    db_engine,
    settings_setup,
    make_user,
    make_membership,
    mfa_keyring,
):
    """会话已完成 MFA 验证，但只持 `settings.read` + 管理类 `audit.read`。"""
    import pyotp

    from app.modules.identity import security as sec

    tenant = settings_setup["tenant"]
    login_name = f"settings-mfa-{uuid.uuid4().hex[:8]}"
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(_module.PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _module._seed_role(
        db_engine,
        tenant["id"],
        member["id"],
        ("settings.read", "audit.read"),
    )
    return {
        "tenant": tenant,
        "member_id": member["id"],
        "login_name": login_name,
        "secret": secret,
    }
