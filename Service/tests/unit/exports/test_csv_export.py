"""Pure CSV export formatting and injection protection."""

import pytest

from app.modules.exports.csv_export import encode_csv
from app.modules.exports.service import (
    ExportImportErrorRow,
    export_import_error_csv,
)
from app.modules.identity.services.common import ServiceError


def test_csv_export_is_canonical_masked_and_formula_safe():
    rows = [
        ExportImportErrorRow(
            row_number=2,
            disposition="error",
            error_codes=["PHONE_INVALID"],
            phone_masked=None,
            display_name="=SUM(1,1)",
            variables={
                "first_name": "+cmd",
                "note": 'He said "hello"',
            },
        )
    ]
    content = export_import_error_csv(
        rows,
        fields=[
            "variables",
            "display_name",
            "phone_masked",
            "error_codes",
            "disposition",
            "row_number",
        ],
    )
    decoded = content.decode("utf-8-sig")
    assert decoded.splitlines()[0] == (
        "row_number,disposition,error_codes,phone_masked,"
        "display_name,variables"
    )
    assert "'=SUM(1,1)" in decoded
    assert '"+cmd"' in decoded
    assert "+8613800000000" not in decoded


def _row(*, row_number: int = 2, display_name: str = "Alice") -> ExportImportErrorRow:
    return ExportImportErrorRow(
        row_number=row_number,
        disposition="error",
        error_codes=["PHONE_INVALID"],
        phone_masked=None,
        display_name=display_name,
        variables={},
    )


def test_csv_export_rejects_more_than_one_thousand_rows():
    with pytest.raises(ServiceError) as exc:
        export_import_error_csv(
            [_row(row_number=index) for index in range(1001)],
            fields=["row_number"],
        )

    assert exc.value.code == "EXPORT_ROW_LIMIT"


def test_csv_export_rejects_more_than_ten_mebibytes():
    with pytest.raises(ServiceError) as exc:
        export_import_error_csv(
            [_row(display_name="x" * (10 * 1024 * 1024))],
            fields=["display_name"],
        )

    assert exc.value.code == "EXPORT_FILE_TOO_LARGE"


def test_shared_csv_encoder_rejects_rows_over_limit():
    with pytest.raises(ServiceError) as exc:
        encode_csv(
            ["id"],
            ({"id": str(index)} for index in range(3)),
            max_rows=2,
            max_bytes=1024,
            row_error="too many rows",
            size_error="too large",
        )

    assert exc.value.code == "EXPORT_ROW_LIMIT"
