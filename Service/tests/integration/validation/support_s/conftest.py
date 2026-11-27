"""validation/support_s 的路径准备：让复用的 identity 测试助手可导入。

本目录用例要用 `support_fixtures.p_login`（P 面登录 + 平台角色种子）与
`totp_helpers`，两者都在 `tests/integration/identity/` 下；测试目录无
`__init__.py`，pytest 只把当前测试文件自己的根目录放进 sys.path，所以这里
显式补 identity 目录。夹具本身（`make_platform_membership`、`make_support_grant`
等）来自上层 `tests/conftest.py`，不需要转出。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))
