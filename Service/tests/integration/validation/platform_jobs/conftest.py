"""validation/platform_jobs 用例的共享夹具转出点。

跨模块 import 一个 pytest 夹具会让 ruff 同时报 F401（import 未用）与 F811
（用例函数参数与 import 同名重定义）——夹具是 pytest 按名字注入的，静态上
「没被当值用过」。集中到 conftest 里 re-export 一次，用例文件只按名字请求，
两条规则就不会再命中。
"""

import sys
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from tests.integration.identity.test_platform_tenants import (  # noqa: F401
    seeded_platform_admin_role,
)
