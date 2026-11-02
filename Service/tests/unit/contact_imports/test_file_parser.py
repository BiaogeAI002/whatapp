"""Bounded F10.01-B contact-file parsing."""

import io
import zipfile
from io import BytesIO

import pytest

from app.modules.contact_imports.schemas import ImportMapping
from app.modules.identity.services.common import ServiceError

CSV_MIME = "text/csv"
XLS_MIME = "application/vnd.ms-excel"
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def test_csv_mapping_quoted_values_and_suggested_headers():
    from app.modules.contact_imports.file_parser import (
        inspect_import_file,
        parse_import_file,
    )

    data = b'Phone,Name,Company\n"13800138000","Alice","A, Inc."\n'
    mapping = ImportMapping(
        phone="Phone",
        display_name="Name",
        custom={"company": "Company"},
    )
    result = parse_import_file(BytesIO(data), CSV_MIME, mapping)
    columns, suggested = inspect_import_file(BytesIO(data), CSV_MIME)

    assert columns == ["Phone", "Name", "Company"]
    assert suggested.phone == "Phone"
    assert suggested.display_name == "Name"
    assert result.rows[0].phone == "13800138000"
    assert result.rows[0].display_name == "Alice"
    assert result.rows[0].variables == {"company": "A, Inc."}


def test_csv_rejects_duplicate_headers_and_missing_mapped_column():
    from app.modules.contact_imports.file_parser import parse_import_file

    with pytest.raises(ServiceError) as duplicate:
        parse_import_file(
            BytesIO(b"Phone,phone\n13800138000,13900139000\n"),
            CSV_MIME,
            ImportMapping(phone="Phone"),
        )
    assert duplicate.value.code == "FILE_HEADER_INVALID"

    with pytest.raises(ServiceError) as missing:
        parse_import_file(
            BytesIO(b"Phone,Name\n13800138000,Alice\n"),
            CSV_MIME,
            ImportMapping(phone="Missing"),
        )
    assert missing.value.code == "FILE_MAPPING_INVALID"


def test_explicit_mapping_accepts_custom_phone_column_name():
    from app.modules.contact_imports.file_parser import parse_import_file

    result = parse_import_file(
        BytesIO("手机号,姓名\n13800138000,Alice\n".encode()),
        CSV_MIME,
        ImportMapping(phone="手机号", display_name="姓名"),
    )
    assert result.rows[0].phone == "13800138000"
    assert result.rows[0].display_name == "Alice"
    assert result.suggested_mapping.phone == "手机号"


def test_column_inspection_keeps_custom_headers_available_for_manual_mapping():
    from app.modules.contact_imports.file_parser import inspect_import_file

    columns, suggestion = inspect_import_file(
        BytesIO("手机号,姓名\n13800138000,Alice\n".encode()), CSV_MIME,
    )
    assert columns == ["手机号", "姓名"]
    assert suggestion is None


def test_sparse_xlsx_has_a_physical_row_budget():
    from openpyxl import Workbook

    from app.modules.contact_imports.file_parser import parse_import_file

    workbook = Workbook()
    sheet = workbook.active
    sheet.cell(1, 1, "Phone")
    sheet.cell(10_002, 1, "13800138000")
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    with pytest.raises(ServiceError) as rejected:
        parse_import_file(stream, XLSX_MIME, ImportMapping(phone="Phone"))
    assert rejected.value.code == "FILE_PARSE_BUDGET_EXCEEDED"


def test_csv_rejects_more_than_one_thousand_data_rows_and_blank_files():
    from app.modules.contact_imports.file_parser import parse_import_file

    over_limit = "Phone\n" + "\n".join(
        f"138{i:08d}" for i in range(1001)
    )
    with pytest.raises(ServiceError) as too_many:
        parse_import_file(
            BytesIO(over_limit.encode()),
            CSV_MIME,
            ImportMapping(phone="Phone"),
        )
    assert too_many.value.code == "FILE_ROW_LIMIT"

    with pytest.raises(ServiceError) as blank:
        parse_import_file(
            BytesIO(b"\n\n"),
            CSV_MIME,
            ImportMapping(phone="Phone"),
        )
    assert blank.value.code == "FILE_HEADER_INVALID"


def test_invalid_row_values_are_kept_for_row_level_validation():
    from app.modules.contact_imports.file_parser import parse_import_file

    result = parse_import_file(
        BytesIO(b"Phone,Name,Company\n,Alice," + b"x" * 501 + b"\n"),
        CSV_MIME,
        ImportMapping(
            phone="Phone",
            display_name="Name",
            custom={"company": "Company"},
        ),
    )
    assert result.rows[0].phone == ""
    assert result.rows[0].variables == {}
    assert result.rows[0].input_errors == [
        "PHONE_REQUIRED",
        "VARIABLE_VALUE_TOO_LONG",
    ]


def test_xlsx_rejects_zip_budget_before_openpyxl():
    from app.modules.contact_imports.file_parser import parse_import_file

    data = BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b"<workbook/>")
        for index in range(201):
            archive.writestr(f"junk/{index}.xml", b"x")

    with pytest.raises(ServiceError) as too_complex:
        parse_import_file(
            BytesIO(data.getvalue()),
            XLSX_MIME,
            ImportMapping(phone="Phone"),
        )
    assert too_complex.value.code == "FILE_PARSE_BUDGET_EXCEEDED"


def test_xlsx_formula_in_mapped_column_is_rejected_without_evaluation():
    from openpyxl import Workbook

    from app.modules.contact_imports.file_parser import parse_import_file

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Phone", "Name"])
    sheet.append(["13800138000", "=1+1"])
    data = io.BytesIO()
    workbook.save(data)

    with pytest.raises(ServiceError) as formula:
        parse_import_file(
            BytesIO(data.getvalue()),
            XLSX_MIME,
            ImportMapping(phone="Phone", display_name="Name"),
        )
    assert formula.value.code == "FILE_FORMULA_NOT_ALLOWED"


def test_xlsx_formula_outside_mapping_is_ignored():
    from openpyxl import Workbook

    from app.modules.contact_imports.file_parser import parse_import_file

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Phone", "Name", "Calculated"])
    sheet.append(["13800138000", "Alice", "=1+1"])
    data = io.BytesIO()
    workbook.save(data)

    result = parse_import_file(
        BytesIO(data.getvalue()),
        XLSX_MIME,
        ImportMapping(phone="Phone", display_name="Name"),
    )
    assert result.rows[0].display_name == "Alice"
    assert result.rows[0].variables == {}


def test_xls_rows_are_parsed_and_formula_workbook_is_rejected():
    import xlwt

    from app.modules.contact_imports.file_parser import parse_import_file

    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Contacts")
    sheet.write(0, 0, "Phone")
    sheet.write(0, 1, "Name")
    sheet.write(1, 0, "13800138000")
    sheet.write(1, 1, "Alice")
    clean = io.BytesIO()
    workbook.save(clean)

    result = parse_import_file(
        BytesIO(clean.getvalue()),
        XLS_MIME,
        ImportMapping(phone="Phone", display_name="Name"),
    )
    assert result.rows[0].display_name == "Alice"

    formula_sheet = workbook.add_sheet("Formula")
    formula_sheet.write(0, 0, "Phone")
    formula_sheet.write(1, 0, xlwt.Formula("1+1"))
    formula = io.BytesIO()
    workbook.save(formula)
    with pytest.raises(ServiceError) as rejected:
        parse_import_file(
            BytesIO(formula.getvalue()),
            XLS_MIME,
            ImportMapping(phone="Phone"),
        )
    assert rejected.value.code == "FILE_FORMULA_NOT_ALLOWED"


def test_csv_rejects_invalid_encoding_and_more_than_fifty_columns():
    from app.modules.contact_imports.file_parser import parse_import_file

    with pytest.raises(ServiceError) as encoding:
        parse_import_file(
            BytesIO(b"Phone\n\xff\n"),
            CSV_MIME,
            ImportMapping(phone="Phone"),
        )
    assert encoding.value.code == "FILE_FORMAT_INVALID"

    headers = ",".join(f"Column {index}" for index in range(51))
    with pytest.raises(ServiceError) as columns:
        parse_import_file(
            BytesIO(f"{headers}\n".encode()),
            CSV_MIME,
            ImportMapping(phone="Column 0"),
        )
    assert columns.value.code == "FILE_COLUMN_LIMIT"
