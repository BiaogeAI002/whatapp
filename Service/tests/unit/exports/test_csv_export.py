"""Pure CSV export formatting and injection protection."""

from app.modules.exports.service import (
    ExportImportErrorRow,
    export_import_error_csv,
)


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
