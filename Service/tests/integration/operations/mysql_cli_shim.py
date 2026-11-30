"""Minimal `mysql` CLI replacement for tests (this box has no mysql client).

Supports exactly the two shapes `app.modules.operations.backup` uses:
`--execute '<sql>'` returning tab-separated rows, and statement streams on stdin
for imports. Only `_test` servers are used by the suite.
"""

from __future__ import annotations

import os
import sys

import pymysql


def _parse(argv: list[str]) -> dict[str, str | None]:
    opts: dict[str, str | None] = {
        "host": "127.0.0.1",
        "port": "3306",
        "user": None,
        "database": None,
        "execute": None,
    }
    index = 0
    while index < len(argv):
        token = argv[index]
        if token.startswith("--"):
            key = token[2:]
            if key in opts:
                opts[key] = argv[index + 1]
                index += 2
                continue
            index += 1
            continue
        # 与 mysql CLI 一致：裸位置参数是默认库（import 路径用的正是这种形态）。
        if not token.startswith("-"):
            opts["database"] = token
        index += 1
    return opts


def _render(value: object) -> str:
    return "NULL" if value is None else str(value)


def main() -> int:
    opts = _parse(sys.argv[1:])
    connection = pymysql.connect(
        host=opts["host"] or "127.0.0.1",
        port=int(opts["port"] or 3306),
        user=opts["user"],
        password=os.environ.get("MYSQL_PWD", ""),
        database=opts["database"],
        charset="utf8mb4",
        client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS,
    )
    try:
        with connection.cursor() as cursor:
            if opts["execute"] is not None:
                cursor.execute(opts["execute"])
                if cursor.description is not None:
                    for row in cursor.fetchall():
                        sys.stdout.write("\t".join(_render(v) for v in row) + "\n")
            else:
                sql = sys.stdin.read()
                if sql.strip():
                    cursor.execute(sql)
                    while cursor.nextset():
                        pass
        connection.commit()
    except Exception as exc:  # noqa: BLE001 - CLI must report and exit non-zero
        sys.stderr.write(str(exc))
        return 1
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
