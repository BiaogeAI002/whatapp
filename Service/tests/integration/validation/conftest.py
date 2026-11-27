"""422 请求形状负向覆盖（新建目录；不改任何既有测试文件）。

复用 quick_replies 目录的既建夹具，避免复制一份租户/成员/角色种子：
以文件路径加载该 conftest，并把其中的 fixture 重新注册到本目录。
"""

import importlib.util
import pathlib

_path = pathlib.Path(__file__).resolve().parent.parent / "quick_replies" / "conftest.py"
_spec = importlib.util.spec_from_file_location("_quick_replies_conftest", _path)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

for _name, _value in vars(_module).items():
    # pytest 8 用 _pytestfixturefunction，pytest 9 改为 _fixture_function_marker；
    # 两个都认，免得换版本就静默少一组夹具。
    if (
        getattr(_value, "_pytestfixturefunction", None) is not None
        or getattr(_value, "_fixture_function_marker", None) is not None
    ):
        globals()[_name] = _value
