"""导出运行时 OpenAPI 到锁定工件。契约变更后必须运行：uv run python scripts/export_openapi.py"""

import json
import os
import sys

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    app = create_app(Settings(app_env="test"))
    out_path = os.path.join(_SERVICE_ROOT, "contracts", "openapi.lock.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(app.openapi(), fh, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
