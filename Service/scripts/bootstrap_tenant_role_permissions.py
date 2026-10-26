#!/usr/bin/env python3
"""Grant newly deployed permissions to an existing tenant role."""

import argparse
import json
import os
import sys

from sqlalchemy.exc import SQLAlchemyError

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.identity.services.common import ServiceError  # noqa: E402
from app.modules.identity.services.tenant_permission_bootstrap import (  # noqa: E402
    bootstrap_role_permissions,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="幂等追加租户角色权限（受控部署入口，无公开 API）"
    )
    parser.add_argument("--tenant", required=True, help="租户代码")
    parser.add_argument("--role", required=True, help="既有角色名称")
    parser.add_argument(
        "--permission",
        action="append",
        required=True,
        dest="permissions",
        help="待追加权限码；可重复传入",
    )
    args = parser.parse_args()
    try:
        result = bootstrap_role_permissions(args.tenant, args.role, args.permissions)
    except ServiceError as exc:
        print(f"授权失败：{exc.message}", file=sys.stderr)
        return 3
    except (ValueError, RuntimeError, SQLAlchemyError) as exc:
        print(f"配置/环境错误：{exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
