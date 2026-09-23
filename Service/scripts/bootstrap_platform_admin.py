#!/usr/bin/env python3
"""经授权运维一次性初始化平台管理员（无公开 bootstrap API；契约 API01）。

用法：uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维
密码经隐藏输入读取（getpass），不出现在命令行参数与日志。
输出 enrollment_challenge_id（5 分钟单次有效）：随后匿名调用
POST /api/v1/platform-auth/mfa/enrollments 完成首次 MFA 绑定。
退出码：0 成功；2 参数用法错误（argparse 自行退出）或配置/环境错误；
3 业务拒绝（邮箱已存在/角色缺失/入参不合法/密码输入被中断），
  以及主体已创建但挑战签发失败（stderr 给出用初始密码登录重取的指引）。
"""

import argparse
import getpass
import os
import sys

from sqlalchemy.exc import SQLAlchemyError

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.identity.services.common import ServiceError  # noqa: E402
from app.modules.identity.services.platform_admin import (  # noqa: E402
    DEFAULT_ROLE_CODE,
    create_platform_admin,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="一次性初始化平台管理员")
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name", required=True)
    parser.add_argument("--role", default=DEFAULT_ROLE_CODE)
    args = parser.parse_args()

    try:
        password = getpass.getpass("初始密码: ")
    except (EOFError, KeyboardInterrupt):
        # 管道关闭或运维中途 Ctrl+C：未读到密码不开任何事务，按业务拒绝退出
        print("密码输入被中断", file=sys.stderr)
        return 3

    try:
        result = create_platform_admin(
            args.email, args.display_name, password, role_code=args.role
        )
    except ServiceError as exc:
        # 业务拒绝与“主体已建但挑战失败”的恢复指引都走统一文案出口（M1：不再打印
        # 原始 SQLAlchemy 异常——其 str 含 INSERT 参数里的 Argon2 哈希）
        print(f"初始化失败：{exc.message}", file=sys.stderr)
        return 3
    except (ValueError, RuntimeError, SQLAlchemyError) as exc:
        # 配置缺失/非法环境变量/库连不上：属环境问题，不走业务退出码
        print(f"配置/环境错误：{exc}", file=sys.stderr)
        return 2

    print(
        f"平台管理员已创建：{result['email']}"
        f"（platform_member_id={result['platform_member_id']}）"
    )
    print(
        f"enrollment_challenge_id={result['enrollment_challenge_id']}"
        f"（{result['expires_at']} 前有效，单次使用）"
    )
    print("下一步：匿名 POST /api/v1/platform-auth/mfa/enrollments 完成首次 MFA 绑定。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
