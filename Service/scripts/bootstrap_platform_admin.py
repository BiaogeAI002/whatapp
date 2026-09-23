#!/usr/bin/env python3
"""经授权运维一次性初始化平台管理员（无公开 bootstrap API；契约 API01）。

用法：uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维
密码经隐藏输入读取（getpass），不出现在命令行参数与日志。
输出 enrollment_challenge_id（5 分钟单次有效）：随后匿名调用
POST /api/v1/platform-auth/mfa/enrollments 完成首次 MFA 绑定。
退出码：0 成功；3 邮箱已存在/角色缺失；2 配置/环境错误。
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

    password = getpass.getpass("初始密码: ")
    try:
        result = create_platform_admin(
            args.email, args.display_name, password, role_code=args.role
        )
    except ServiceError as exc:
        # 业务拒绝（邮箱已存在/角色缺失）：可重试的运维决策，与环境故障区分退出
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
