"""Standalone reconciliation worker metadata regression."""

import os
import subprocess
import sys
from pathlib import Path


def test_reconciliation_module_registers_message_foreign_key_metadata():
    """The standalone worker must import every table referenced by message rows."""

    service_root = Path(__file__).resolve().parents[3]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(service_root)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from app.db import Base\n"
                "from app.modules.conversations.message_reconciliation "
                "import recover_stale_submitting_messages\n"
                "Base.metadata.sorted_tables\n"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )
    assert result.returncode == 0, result.stderr
