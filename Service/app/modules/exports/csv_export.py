"""Shared bounded CSV encoding and spreadsheet formula protection."""

import csv
import io
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app.modules.identity.services.common import ServiceError


def sanitize_csv_value(value: object | None) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{text}"
    return text


def encode_csv(
    fields: Sequence[str],
    rows: Iterable[Mapping[str, Any] | Sequence[object]],
    *,
    max_rows: int,
    max_bytes: int,
    row_error: str,
    size_error: str,
) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(fields)
    row_count = 0
    for row in rows:
        row_count += 1
        if row_count > max_rows:
            raise ServiceError(
                "EXPORT_ROW_LIMIT",
                row_error,
                status_code=422,
            )
        values = (
            [row[field] for field in fields]
            if isinstance(row, Mapping)
            else list(row)
        )
        writer.writerow([sanitize_csv_value(value) for value in values])
    content = ("\ufeff" + output.getvalue()).encode("utf-8")
    if len(content) > max_bytes:
        raise ServiceError(
            "EXPORT_FILE_TOO_LARGE",
            size_error,
            status_code=422,
        )
    return content
