"""复用 `tests/integration/contact_imports/conftest.py` 的夹具（跨目录按路径加载）。

只搬 fixture 对象；`client`/`db_engine`/`make_*` 由上层 conftest 提供。
两个 fixture 标记属性都认（pytest 8 `_pytestfixturefunction`、
pytest 9 `_fixture_function_marker`）。见 `../README.md` 的两条静默坑。
"""

import importlib.util
import pathlib

_path = pathlib.Path(__file__).resolve().parent.parent.parent / "contact_imports" / "conftest.py"
_spec = importlib.util.spec_from_file_location("_contact_imports_conftest", _path)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

for _name, _value in vars(_module).items():
    if (
        getattr(_value, "_pytestfixturefunction", None) is not None
        or getattr(_value, "_fixture_function_marker", None) is not None
    ):
        globals()[_name] = _value
