"""Report or apply missing runtime operation coverage in handwritten OpenAPI."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.openapi_contract import (  # noqa: E402
    compare_operations,
    load_document,
    missing_schema_closure,
    synchronized_document,
)

DEFAULT_RUNTIME = ROOT / "Service/contracts/openapi.lock.json"
DEFAULT_DOCUMENT = ROOT / "docs/api/OPENAPI-31.json"


def _serialize(document: dict[str, object]) -> bytes:
    return (
        json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")


def _atomic_write(path: Path, content: bytes) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Report missing documented operations by default. "
            "Only --write changes the handwritten OpenAPI file."
        )
    )
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--document", type=Path, default=DEFAULT_DOCUMENT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Return 1 when the document needs synchronization.",
    )
    mode.add_argument(
        "--write",
        action="store_true",
        help="Atomically apply missing runtime operations and schemas.",
    )
    args = parser.parse_args(argv)

    runtime = load_document(args.runtime)
    document = load_document(args.document)
    try:
        synchronized = synchronized_document(runtime, document)
    except ValueError as error:
        print(f"sync failed: {error}")
        return 2

    output = _serialize(synchronized)
    current = args.document.read_bytes()
    changed = current != output
    missing_operations = compare_operations(runtime, document).missing_operations
    missing_schemas = missing_schema_closure(runtime, document)
    summary = (
        f"{len(missing_operations)} operations, "
        f"{len(missing_schemas)} schemas"
    )

    if args.check:
        if changed:
            print(f"out of sync {args.document}: {summary}")
            return 1
        print(f"unchanged {args.document}")
        return 0

    if not args.write:
        if changed:
            print(f"would write {args.document}: {summary}")
        else:
            print(f"unchanged {args.document}")
        return 0

    if not changed:
        print(f"unchanged {args.document}")
        return 0
    _atomic_write(args.document, output)
    print(f"wrote {args.document}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
