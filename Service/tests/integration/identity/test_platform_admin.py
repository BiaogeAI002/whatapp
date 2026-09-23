"""平台管理员 bootstrap：三表主体单事务落库、platform enrollment 挑战签发、冲突零写入。

裸 text() INSERT 的列名/类型/非空只有真实 MySQL 能验证，故用集成测试而非会话桩。
"""

import importlib.util
import sys
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import (
    AuthChallenge,
    PlatformMemberRole,
    PlatformMembership,
    User,
)
from app.modules.identity.services import platform_admin
from app.modules.identity.services.common import ServiceError, iso
from app.modules.identity.services.platform_admin import create_platform_admin

# 迁移种子 platform_admin 的固定 id：与 rev1 迁移一致，角色行可按同一标识断言
_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_COUNTED_TABLES = (
    "users",
    "platform_memberships",
    "platform_member_roles",
    "auth_challenges",
)


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """clean_tables 会连迁移种子一并清空，platform_admin 角色由用例自行重建。"""
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " 'platform_admin', '平台管理员', 1)"
            ),
            {"id": _BOOTSTRAP_ROLE_ID},
        )
    return _BOOTSTRAP_ROLE_ID


def _counts(db_engine) -> dict[str, int]:
    """bootstrap 涉及的四张表行数：重复初始化必须一张都不增。"""
    with db_engine.begin() as conn:
        return {
            table: int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())
            for table in _COUNTED_TABLES
        }


def test_first_create_lands_subject_and_platform_enrollment_challenge(
    seeded_platform_admin_role, db_engine
):
    result = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")

    # 返回值只带主体标识与挑战能力：绑定 URI 不经 bootstrap，仅 enrollments 端点一次展示
    assert result["email"] == "ops@synth.cn"
    assert result["platform_member_id"]
    assert result["enrollment_challenge_id"]
    assert result["expires_at"]
    assert "otpauth_uri" not in result

    assert _counts(db_engine) == {
        "users": 1,
        "platform_memberships": 1,
        "platform_member_roles": 1,
        "auth_challenges": 1,
    }

    with db.session() as session:
        user = session.execute(
            select(User).where(User.email_normalized == "ops@synth.cn")
        ).scalar_one()
        # 初始密码以 Argon2 哈希落库且账号未禁用：运维稍后凭它走 platform 登录
        assert sec.verify_password(user.password_hash, "Passw0rd!123")
        assert user.mfa_secret_ref is None
        assert user.disabled is False

        membership = session.execute(
            select(PlatformMembership).where(
                PlatformMembership.id == result["platform_member_id"]
            )
        ).scalar_one()
        assert membership.user_id == user.id
        assert membership.display_name == "运维管理员"
        assert membership.status == "active"

        link = session.execute(
            select(PlatformMemberRole).where(
                PlatformMemberRole.platform_membership_id == membership.id
            )
        ).scalar_one()
        assert link.role_id == seeded_platform_admin_role

        challenge = session.execute(
            select(AuthChallenge).where(AuthChallenge.user_id == user.id)
        ).scalar_one()
        # platform 受众配对不变量：tenant_id 必须为 NULL；能力凭据只存 hash 不存原文
        assert challenge.audience == "platform"
        assert challenge.tenant_id is None
        assert challenge.purpose == "mfa_enrollment"
        assert challenge.status == "pending"
        assert challenge.subject_id == membership.id
        assert challenge.challenge_hash == sec.token_hash(result["enrollment_challenge_id"])
        assert result["expires_at"] == iso(challenge.expires_at)


def test_duplicate_email_rejected_with_zero_partial_writes(
    seeded_platform_admin_role, db_engine
):
    first = create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")
    before = _counts(db_engine)

    with pytest.raises(ServiceError) as err:
        create_platform_admin("ops@synth.cn", "再来一个管理员", "Passw0rd!456")

    assert err.value.code == "STATE_CONFLICT"
    assert err.value.status_code == 409
    # 查重先于任何写入：四张表行数与既有主体内容都保持不变
    assert _counts(db_engine) == before

    with db.session() as session:
        membership = session.execute(
            select(PlatformMembership).where(
                PlatformMembership.id == first["platform_member_id"]
            )
        ).scalar_one()
        assert membership.display_name == "运维管理员"


def test_unknown_role_code_rejected_without_writes(clean_tables, db_engine):
    with pytest.raises(ServiceError) as err:
        create_platform_admin(
            "ops@synth.cn", "运维管理员", "Passw0rd!123", role_code="ghost_role"
        )

    assert err.value.code == "STATE_CONFLICT"
    assert err.value.status_code == 409
    assert _counts(db_engine) == {
        "users": 0,
        "platform_memberships": 0,
        "platform_member_roles": 0,
        "auth_challenges": 0,
    }


def test_disabled_role_rejected_without_writes(clean_tables, db_engine):
    # 角色存在但已停用：授权目标必须 enabled，否则初始化同样整体拒绝
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " 'platform_viewer', '停用角色', 0)"
            ),
            {"id": "00000000-0000-4000-8000-000000000202"},
        )

    with pytest.raises(ServiceError) as err:
        create_platform_admin(
            "ops@synth.cn", "运维管理员", "Passw0rd!123", role_code="platform_viewer"
        )

    assert err.value.code == "STATE_CONFLICT"
    assert err.value.status_code == 409
    assert _counts(db_engine) == {
        "users": 0,
        "platform_memberships": 0,
        "platform_member_roles": 0,
        "auth_challenges": 0,
    }


def test_empty_password_rejected_without_writes(seeded_platform_admin_role, db_engine):
    # 空口令的平台管理员尚未绑 MFA：任何知道该邮箱的人都能直接登录，入口即拒、零写入
    for password in ("", "   "):
        with pytest.raises(ServiceError) as err:
            create_platform_admin("ops@synth.cn", "运维管理员", password)
        assert err.value.code == "INVALID_REQUEST"
        assert err.value.status_code == 400
    assert _counts(db_engine) == {
        "users": 0,
        "platform_memberships": 0,
        "platform_member_roles": 0,
        "auth_challenges": 0,
    }


def test_blank_or_oversized_identity_fields_rejected_without_writes(
    seeded_platform_admin_role, db_engine
):
    # 空邮箱/空显示名/超列宽显示名都在应用层拒绝，不给 MySQL 1406 冒充环境错误的机会
    cases = (
        ("", "运维"),
        ("   ", "运维"),
        ("ops@synth.cn", ""),
        ("ops@synth.cn", "   "),
        ("ops@synth.cn", "显" * 81),
    )
    for email, display_name in cases:
        with pytest.raises(ServiceError) as err:
            create_platform_admin(email, display_name, "Passw0rd!123")
        assert err.value.code == "INVALID_REQUEST"
        assert err.value.status_code == 400
    assert _counts(db_engine) == {
        "users": 0,
        "platform_memberships": 0,
        "platform_member_roles": 0,
        "auth_challenges": 0,
    }


def test_integrity_race_on_duplicate_email_maps_to_state_conflict(
    monkeypatch, make_user, seeded_platform_admin_role, db_engine
):
    # 并发窗口复现：查重通过后他者先落同邮箱，INSERT 才撞 uq_users_email
    make_user(email_normalized="ops@synth.cn")
    before = _counts(db_engine)
    monkeypatch.setattr(platform_admin, "_email_taken", lambda _session, _email: False)

    with pytest.raises(ServiceError) as err:
        create_platform_admin("ops@synth.cn", "运维管理员", "Passw0rd!123")

    # 撞唯一键与查重拒绝收敛到同一业务语义；rollback 后四表一格不增
    assert err.value.code == "STATE_CONFLICT"
    assert err.value.status_code == 409
    assert _counts(db_engine) == before


def test_challenge_failure_keeps_subject_and_cli_prints_recovery_guidance(
    monkeypatch, capsys, seeded_platform_admin_role, db_engine
):
    # 方案 b：主体先落库；挑战失败必须保留主体，并由 CLI 给出重取 enrollment 挑战的指引
    def _boom(*_args, **_kwargs):
        raise RuntimeError("challenge store down")

    monkeypatch.setattr(platform_admin, "create_challenge", _boom)

    spec = importlib.util.spec_from_file_location(
        "bootstrap_platform_admin_under_test",
        Path(__file__).resolve().parents[3] / "scripts" / "bootstrap_platform_admin.py",
    )
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(
        sys,
        "argv",
        ["bootstrap_platform_admin.py", "--email", "ops@synth.cn", "--display-name", "运维"],
    )
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": "Passw0rd!123")

    exit_code = cli.main()

    assert exit_code == 3
    err = capsys.readouterr().err
    assert "主体已创建" in err
    assert "platform-auth" in err and "重取" in err
    # 主体三行保留、挑战 0 行：邮箱已被占用的事实可见，恢复指引才有意义
    assert _counts(db_engine) == {
        "users": 1,
        "platform_memberships": 1,
        "platform_member_roles": 1,
        "auth_challenges": 0,
    }
