"""Bounded CSV/XLS/XLSX parsing for contact-import file inputs."""

import csv
import io
import math
import struct
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import BinaryIO

import xlrd
from openpyxl import load_workbook
from xlrd.compdoc import CompDoc

from app.modules.contact_imports import schemas as sch
from app.modules.identity.services.common import ServiceError

CSV_MIME = "text/csv"
XLS_MIME = "application/vnd.ms-excel"
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 1_000
MAX_PHYSICAL_ROWS = 10_001
MAX_COLUMNS = 50
MAX_CELL_CHARS = 4_096
MAX_XLSX_ENTRIES = 200
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 100

_ALIASES = {
    "phone": {"phone", "phone_number", "whatsapp_number"},
    "display_name": {"display_name", "name"},
    "first_name": {"first_name", "given_name"},
    "last_name": {"last_name", "family_name"},
    "other": {"other"},
}


@dataclass(frozen=True)
class ParsedImportFile:
    rows: list["ParsedImportRow"]
    columns: list[str]
    suggested_mapping: sch.ImportMapping


@dataclass(frozen=True)
class ParsedImportRow:
    phone: str
    display_name: str | None
    variables: dict[str, str]
    input_errors: list[str]


@dataclass(frozen=True)
class _Table:
    columns: list[str]
    rows: list[list[str]]
    formula_cells: set[tuple[int, int]]
    has_unlocated_formula: bool = False


def _service_error(code: str, message: str) -> ServiceError:
    return ServiceError(code, message, status_code=422)


def _read_bytes(stream: BinaryIO) -> bytes:
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise _service_error("FILE_TOO_LARGE", "文件超过 10 MiB")
    return data


def _normalized_headers(values: Iterable[object]) -> list[str]:
    headers: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is None or not str(value).strip():
            raise _service_error("FILE_HEADER_INVALID", "表头不能为空")
        header = str(value).strip()
        if len(header) > 80 or any(ord(char) < 32 for char in header):
            raise _service_error("FILE_HEADER_INVALID", "表头格式无效")
        normalized = header.casefold()
        if normalized in seen:
            raise _service_error("FILE_HEADER_INVALID", "表头名称不能重复")
        seen.add(normalized)
        headers.append(header)
    if not headers:
        raise _service_error("FILE_HEADER_INVALID", "文件缺少表头")
    if len(headers) > MAX_COLUMNS:
        raise _service_error("FILE_COLUMN_LIMIT", "表格最多支持 50 列")
    return headers


def _text_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _service_error("FILE_FORMAT_INVALID", "表格包含非有限数值")
        return str(int(value)) if value.is_integer() else format(value, ".15g")
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    text = str(value).strip()
    if len(text) > MAX_CELL_CHARS:
        raise _service_error("FILE_CELL_TOO_LARGE", "单元格文本超过 500 字符")
    return text


def _suggest_mapping(columns: list[str]) -> sch.ImportMapping:
    normalized = {column.casefold(): column for column in columns}
    values: dict[str, str] = {}
    used: set[str] = set()
    for target, aliases in _ALIASES.items():
        match = next(
            (
                normalized[alias]
                for alias in aliases
                if alias in normalized and normalized[alias].casefold() not in used
            ),
            None,
        )
        if match is not None:
            values[target] = match
            used.add(match.casefold())
    if "phone" not in values:
        raise _service_error("FILE_MAPPING_INVALID", "未识别到号码列")
    return sch.ImportMapping(
        phone=values["phone"],
        display_name=values.get("display_name"),
        first_name=values.get("first_name"),
        last_name=values.get("last_name"),
        other=values.get("other"),
    )


def _mapped_indexes(mapping: sch.ImportMapping, columns: list[str]) -> dict[int, str]:
    indexes = {column.casefold(): index for index, column in enumerate(columns)}
    mapped: dict[int, str] = {}
    assignments = [
        (mapping.phone, "phone"),
        (mapping.display_name, "display_name"),
        (mapping.first_name, "first_name"),
        (mapping.last_name, "last_name"),
        (mapping.other, "other"),
        *((column, key) for key, column in mapping.custom.items()),
    ]
    for column, target in assignments:
        if column is None:
            continue
        index = indexes.get(column.casefold())
        if index is None:
            raise _service_error("FILE_MAPPING_INVALID", "映射列不存在")
        mapped[index] = target
    return mapped


def _row_values(
    raw: list[str],
    *,
    columns: list[str],
    mapped: dict[int, str],
) -> ParsedImportRow | None:
    if not any(value.strip() for value in raw):
        return None
    if len(raw) > len(columns) and any(value.strip() for value in raw[len(columns) :]):
        raise _service_error("FILE_HEADER_INVALID", "数据行包含表头之外的列")
    padded = (raw + [""] * len(columns))[: len(columns)]
    phone = ""
    display_name: str | None = None
    variables: dict[str, str] = {}
    input_errors: list[str] = []
    for index, target in mapped.items():
        value = padded[index]
        if target == "phone":
            phone = value
            if not phone:
                input_errors.append("PHONE_REQUIRED")
            elif len(phone) > 32:
                input_errors.append("PHONE_TOO_LONG")
        elif target == "display_name":
            if len(value) > 80:
                input_errors.append("DISPLAY_NAME_TOO_LONG")
            else:
                display_name = value or None
        elif value:
            if len(value) > 500:
                input_errors.append("VARIABLE_VALUE_TOO_LONG")
            else:
                variables[target] = value
    return ParsedImportRow(
        phone=phone,
        display_name=display_name,
        variables=variables,
        input_errors=input_errors,
    )


def _csv_table(data: bytes) -> _Table:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _service_error("FILE_FORMAT_INVALID", "CSV 必须使用 UTF-8 编码") from exc
    if not text.strip():
        raise _service_error("FILE_HEADER_INVALID", "文件缺少表头")
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t").delimiter
    except csv.Error:
        delimiter = ","
    parsed = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    if not parsed:
        raise _service_error("FILE_HEADER_INVALID", "文件缺少表头")
    columns = _normalized_headers(parsed[0])
    rows = parsed[1:]
    if len([row for row in rows if any(str(v).strip() for v in row)]) > MAX_ROWS:
        raise _service_error("FILE_ROW_LIMIT", "文件最多支持 1000 行")
    return _Table(columns=columns, rows=rows, formula_cells=set())


def _xlsx_table(data: bytes) -> _Table:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_XLSX_ENTRIES:
                raise _service_error(
                    "FILE_PARSE_BUDGET_EXCEEDED",
                    "表格结构过于复杂",
                )
            uncompressed = sum(info.file_size for info in infos)
            compressed = sum(info.compress_size for info in infos)
            if uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise _service_error(
                    "FILE_PARSE_BUDGET_EXCEEDED",
                    "表格解压后过大",
                )
            if compressed and uncompressed / compressed > MAX_XLSX_COMPRESSION_RATIO:
                raise _service_error(
                    "FILE_PARSE_BUDGET_EXCEEDED",
                    "表格压缩比异常",
                )
    except zipfile.BadZipFile as exc:
        raise _service_error("FILE_FORMAT_INVALID", "XLSX 文件结构无效") from exc

    try:
        workbook = load_workbook(
            io.BytesIO(data),
            read_only=True,
            data_only=False,
            keep_links=False,
        )
    except Exception as exc:
        raise _service_error("FILE_FORMAT_INVALID", "XLSX 文件无法读取") from exc
    try:
        worksheet = workbook.worksheets[0]
        # 空白占位行同样消耗解析资源，不能只用非空联系人行数限制工作量。
        if (worksheet.max_row or 0) > MAX_PHYSICAL_ROWS:
            raise _service_error("FILE_PARSE_BUDGET_EXCEEDED", "表格物理行数过多")
        if (worksheet.max_column or 0) > MAX_COLUMNS:
            raise _service_error("FILE_COLUMN_LIMIT", "表格最多支持 50 列")

        def bounded_rows() -> Iterator[tuple]:
            # 部分工作簿没有 dimension；实际迭代同样设限，不能只信任元数据。
            for physical_index, cells in enumerate(worksheet.iter_rows(values_only=False), 1):
                if physical_index > MAX_PHYSICAL_ROWS:
                    raise _service_error("FILE_PARSE_BUDGET_EXCEEDED", "表格物理行数过多")
                yield cells

        iterator = bounded_rows()
        first = next((row for row in iterator if any(cell.value is not None for cell in row)), None)
        if first is None:
            raise _service_error("FILE_HEADER_INVALID", "文件缺少表头")
        columns = _normalized_headers(cell.value for cell in first)
        rows: list[list[str]] = []
        formula_cells: set[tuple[int, int]] = set()
        for row_index, row in enumerate(iterator, start=2):
            if any(getattr(cell, "data_type", None) == "f" for cell in row):
                for column_index, cell in enumerate(row):
                    if getattr(cell, "data_type", None) == "f":
                        formula_cells.add((row_index, column_index))
            values = [_text_value(cell.value) for cell in row]
            if any(values):
                if len(rows) >= MAX_ROWS:
                    raise _service_error("FILE_ROW_LIMIT", "文件最多支持 1000 行")
                if len(values) > len(columns) and any(values[len(columns) :]):
                    raise _service_error("FILE_HEADER_INVALID", "数据行包含表头之外的列")
                rows.append(values)
        return _Table(columns, rows, formula_cells)
    finally:
        workbook.close()


def _xls_has_formula(data: bytes) -> bool:
    try:
        compound = CompDoc(data)
        stream = compound.get_named_stream("Workbook")
        if stream is None:
            stream = compound.get_named_stream("Book")
    except Exception as exc:
        raise _service_error("FILE_FORMAT_INVALID", "XLS 文件结构无效") from exc
    if stream is None:
        raise _service_error("FILE_FORMAT_INVALID", "XLS 工作簿流不存在")
    position = 0
    while position + 4 <= len(stream):
        record_type, record_length = struct.unpack_from("<HH", stream, position)
        if record_type == 0x0006:
            return True
        position += 4 + record_length
    if position != len(stream):
        raise _service_error("FILE_FORMAT_INVALID", "XLS 记录结构无效")
    return False


def _xls_table(data: bytes) -> _Table:
    try:
        workbook = xlrd.open_workbook(file_contents=data, on_demand=True)
    except Exception as exc:
        raise _service_error("FILE_FORMAT_INVALID", "XLS 文件无法读取") from exc
    try:
        if workbook.nsheets == 0:
            raise _service_error("FILE_HEADER_INVALID", "文件缺少工作表")
        sheet = workbook.sheet_by_index(0)
        if sheet.nrows == 0:
            raise _service_error("FILE_HEADER_INVALID", "文件缺少表头")
        columns = _normalized_headers(sheet.row_values(0))
        if sheet.ncols > len(columns):
            raise _service_error("FILE_HEADER_INVALID", "数据包含表头之外的列")
        rows: list[list[str]] = []
        for row_index in range(1, sheet.nrows):
            values: list[str] = []
            for cell in sheet.row(row_index):
                if cell.ctype == xlrd.XL_CELL_DATE:
                    values.append(
                        _text_value(
                            xlrd.xldate_as_datetime(
                                float(cell.value),
                                workbook.datemode,
                            )
                        )
                    )
                    continue
                values.append(_text_value(cell.value))
            if any(values):
                if len(rows) >= MAX_ROWS:
                    raise _service_error("FILE_ROW_LIMIT", "文件最多支持 1000 行")
                rows.append(values)
        return _Table(
            columns,
            rows,
            formula_cells=set(),
            has_unlocated_formula=_xls_has_formula(data),
        )
    finally:
        workbook.release_resources()


def _load_table(stream: BinaryIO, detected_mime: str) -> _Table:
    data = _read_bytes(stream)
    if detected_mime == CSV_MIME:
        return _csv_table(data)
    if detected_mime == XLS_MIME:
        return _xls_table(data)
    if detected_mime == XLSX_MIME:
        return _xlsx_table(data)
    raise _service_error("FILE_TYPE_NOT_ALLOWED", "文件类型不受支持")


def _mapped_rows(
    table: _Table,
    mapping: sch.ImportMapping,
) -> list[ParsedImportRow]:
    mapped = _mapped_indexes(mapping, table.columns)
    if table.has_unlocated_formula:
        formula_message = "XLS 映射表包含公式，公式不允许导入"
        raise _service_error("FILE_FORMULA_NOT_ALLOWED", formula_message)
    used_indexes = set(mapped)
    if any(
        row_index >= 2 and column_index in used_indexes
        for row_index, column_index in table.formula_cells
    ):
        raise _service_error(
            "FILE_FORMULA_NOT_ALLOWED",
            "映射单元格包含公式，公式不允许导入",
        )
    rows: list[ParsedImportRow] = []
    for raw in table.rows:
        row = _row_values(raw, columns=table.columns, mapped=mapped)
        if row is not None:
            rows.append(row)
    if not rows:
        raise _service_error("FILE_FORMAT_INVALID", "表格没有可导入的数据行")
    return rows


def parse_import_file(
    stream: BinaryIO,
    detected_mime: str,
    mapping: sch.ImportMapping,
) -> ParsedImportFile:
    table = _load_table(stream, detected_mime)
    try:
        suggested_mapping = _suggest_mapping(table.columns)
    except ServiceError:
        # 自定义表头可以由调用方显式映射；建议映射缺失不应否定已通过
        # schema 校验的显式 mapping。
        suggested_mapping = mapping
    return ParsedImportFile(
        rows=_mapped_rows(table, mapping),
        columns=table.columns,
        suggested_mapping=suggested_mapping,
    )


def inspect_import_file(
    stream: BinaryIO,
    detected_mime: str,
) -> tuple[list[str], sch.ImportMapping | None]:
    table = _load_table(stream, detected_mime)
    try:
        suggested = _suggest_mapping(table.columns)
    except ServiceError:
        # 未识别的表头仍可供成员选择号码列，不猜测首列就是号码。
        suggested = None
    return table.columns, suggested
