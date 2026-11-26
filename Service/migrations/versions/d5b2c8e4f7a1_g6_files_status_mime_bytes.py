"""G6 下一批：files.status 封闭枚举 + files.detected_mime 规范字节

Revision ID: d5b2c8e4f7a1
Revises: a6c2f8e4d9b7
Create Date: 2026-11-26

G6 下一批第 1 笔（files 模块两列，同一次迁移）。两列的隐患形态不同，所以约束
形态也不同：

- `files.status`：值域是封闭的 8 个状态，且是 `FileView.status` 的 Literal 输入。
  原 CHECK 用库默认 `utf8mb4_0900_ai_ci` 比对 `IN (...)`，raw 写入 `'READY'`
  能过 CHECK，随后读接口在 Literal 反序列化时 500。本迁移把它收紧成
  `CAST(status AS BINARY) IN (CAST('ready' AS BINARY), ...)`。

- `files.detected_mime`：**值域是开放的**——`_detected_mime()` 用 filetype 嗅探
  任意真实类型（`video/mp4`、`application/zip` …），联系导入用 `text/csv` /
  xls 系列，隐私导出用 `application/json`，被拒文件也会保留嗅探结果。所以不能
  按 4 个可发送 MIME 做封闭枚举（那会把合法的拒收/导入路径直接打断），只约束
  **字节规范形**：非空，且与自身的 `LOWER(TRIM(...))` 逐字节相同。ai_ci 下
  `'IMAGE/PNG'` 与 `'image/png'` 相等，这条把大小写变体挡在写入侧。

边界与取舍：
- 不做存量归一化：预检按 `CAST(... AS BINARY)` 找非规范存量，发现即列 HEX 抛错
  中止，不静默 LOWER/TRIM、不猜测映射（与 G1/C/前几批一致）。发现存量时先人工
  核对并清理，再重跑本 revision；DDL 在预检通过之后才执行。
- 不改列类型/collation；`files.status` 仍是 DROP+ADD 同一条 ALTER，避免两条
  CHECK 前后不一致的窗口。新增的 `chk_files_detected_mime` 是该列第一条 CHECK。
- 尾随空格在本库**不是**洞：`utf8mb4_0900_ai_ci` 是 NO PAD，`'image/png '`
  本来就不等于 `'image/png'`（实测 `SELECT 'image/png ' = 'image/png'` → 0）；
  真正的洞是大小写等价。规范形检查顺带覆盖了空白，但别把它当成新增防线。
- 不碰同表其它 CHECK（`chk_files_purpose`、`chk_files_creator_shape`、
  `chk_files_upload_terminal_shape`）、索引与列。
- down 恢复 `status IN (...)` 与删除 mime 约束：恢复大小写不敏感语义、并允许
  再写入任意字节的 detected_mime，属不可逆点，docstring 记录。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5b2c8e4f7a1"
down_revision: str | None = "a6c2f8e4d9b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_CONSTRAINT = "chk_files_status"
_STATUSES: tuple[str, ...] = (
    "pending_upload",
    "quarantined",
    "scanning",
    "ready",
    "rejected",
    "retrying",
    "failed",
    "deleted",
)
_MIME_CONSTRAINT = "chk_files_detected_mime"
# 开放值域只约束规范形：非空，且字节等于它自身的小写去空白形式。
_MIME_CANONICAL = (
    "(detected_mime IS NULL OR (CHAR_LENGTH(detected_mime) > 0 "
    "AND CAST(detected_mime AS BINARY) = "
    "CAST(LOWER(TRIM(detected_mime)) AS BINARY)))"
)


def _exact_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"CAST('{value}' AS BINARY)" for value in values)


def _legacy_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    conn = op.get_bind()
    bad_status = list(
        conn.execute(
            sa.text(
                "SELECT DISTINCT HEX(status) FROM files "
                f"WHERE CAST(status AS BINARY) NOT IN ({_exact_in(_STATUSES)}) "
                "ORDER BY 1"
            )
        ).scalars()
    )
    bad_mime = list(
        conn.execute(
            sa.text(
                "SELECT DISTINCT HEX(detected_mime) FROM files "
                f"WHERE NOT {_MIME_CANONICAL} ORDER BY 1"
            )
        ).scalars()
    )
    if bad_status or bad_mime:
        raise RuntimeError(
            f"{revision}: files 存在非规范字节（HEX），拒绝静默归一化: "
            f"status={bad_status} detected_mime={bad_mime}"
        )
    # 同一张表的两个约束放进**同一条** ALTER：MySQL 的 DDL 是隐式提交的，拆成两条
    # 时第二条失败会留下「status 已收紧、mime 还没有」的半套状态。合成一条后要么
    # 两条都上、要么都不上。
    conn.exec_driver_sql(
        f"ALTER TABLE files DROP CHECK {_STATUS_CONSTRAINT}, "
        f"ADD CONSTRAINT {_STATUS_CONSTRAINT} "
        f"CHECK (CAST(status AS BINARY) IN ({_exact_in(_STATUSES)})), "
        f"ADD CONSTRAINT {_MIME_CONSTRAINT} CHECK ({_MIME_CANONICAL})"
    )


def downgrade() -> None:
    conn = op.get_bind()
    # 回退同样合成一条，避免「mime 已删、status 还是字节精确」的半套状态。
    conn.exec_driver_sql(
        f"ALTER TABLE files DROP CHECK {_MIME_CONSTRAINT}, "
        f"DROP CHECK {_STATUS_CONSTRAINT}, "
        f"ADD CONSTRAINT {_STATUS_CONSTRAINT} "
        f"CHECK (status IN ({_legacy_in(_STATUSES)}))"
    )
