"""Read-only decryptability preflight; run it before and after a SECRET_KEY change."""

import os
import sys

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.operations.ciphertext_preflight import (  # noqa: E402
    ciphertext_preflight_cli,
)

if __name__ == "__main__":
    raise SystemExit(ciphertext_preflight_cli())
