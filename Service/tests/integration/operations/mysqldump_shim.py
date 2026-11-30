"""Minimal `mysqldump` replacement for tests (this box has no mysql client).

Emits `CREATE TABLE` from SHOW CREATE TABLE plus one INSERT per row, which the
`mysql_cli_shim` import path replays. Data volume in `_test` schemas is small.
"""

from __future__ import annotations

import datetime
import decimal
import os
import sys

import pymysql


def _sql_literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float, decimal.Decimal)):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return "X'" + bytes(value).hex() + "'"
    if isinstance(value, datetime.datetime):
        return "'" + value.isoformat(sep=" ", timespec="microseconds") + "'"
    if isinstance(value, datetime.date):
        return "'" + value.isoformat() + "'"
    if isinstance(value, datetime.timedelta):
        total = int(value.total_seconds())
        sign = "-" if total < 0 else ""
        total = abs(total)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"'{sign}{hours:02d}:{minutes:02d}:{seconds:02d}'"
    text = (
        str(value)
        .replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace("\x00", "\\0")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )
    return "'" + text + "'"


def _parse(argv: list[str]) -> dict[str, str | None]:
    opts: dict[str, str | None] = {
        "host": "127.0.0.1",
        "port": "3306",
        "user": None,
        "database": None,
    }
    for index, token in enumerate(argv):
        if token.startswith("--"):
            key = token[2:]
            if key in {"host", "port", "user", "database"} and index + 1 < len(argv):
                opts[key] = argv[index + 1]
            continue
        if index == len(argv) - 1:
            opts["database"] = token
    return opts


def main() -> int:
    opts = _parse(sys.argv[1:])
    connection = pymysql.connect(
        host=opts["host"] or "127.0.0.1",
        port=int(opts["port"] or 3306),
        user=opts["user"],
        password=os.environ.get("MYSQL_PWD", ""),
        database=opts["database"],
        charset="utf8mb4",
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT TABLE_NAME FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'"
            )
            tables = [row[0] for row in cursor.fetchall()]
            sys.stdout.write("SET FOREIGN_KEY_CHECKS=0;\n")
            for table in tables:
                cursor.execute(f"SHOW CREATE TABLE `{table}`")
                create = cursor.fetchone()[1]
                sys.stdout.write(f"DROP TABLE IF EXISTS `{table}`;\n{create};\n")
                cursor.execute(f"SELECT * FROM `{table}`")
                columns = [item[0] for item in cursor.description]
                column_list = ",".join(f"`{name}`" for name in columns)
                rows = cursor.fetchall()
                if not rows:
                    continue
                for row in rows:
                    values = ",".join(_sql_literal(value) for value in row)
                    sys.stdout.write(
                        f"INSERT INTO `{table}` ({column_list}) VALUES ({values});\n"
                    )
            sys.stdout.write("SET FOREIGN_KEY_CHECKS=1;\n")
    except Exception as exc:  # noqa: BLE001 - CLI must report and exit non-zero
        sys.stderr.write(str(exc))
        return 1
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
