"""D11：本人外发附件历史列表（只读端点）集成测试。

覆盖：本人 ready 可见、他人/入站/非 ready/超限不可见；键集分页不重不漏；
畸形/篡改/跨成员游标 400（含有效游标的非规范写法）；MIME 按字节精确过滤；
无 messages.send 403；响应字段白名单、不签票据；
`Cache-Control` 与 limit 越界 422。
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.files.models import FileRecord
from app.modules.files.schemas import MESSAGE_ATTACHMENT_MIMES

URL = "/api/v1/message-attachments"
ORIGIN = {"Origin": "http://testserver"}


def _now(offset_seconds: int = 0) -> datetime:
    return datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=offset_seconds)


def _seed_file(
    db_engine,
    tenant_id: str,
    *,
    created_by: str | None,
    status: str = "ready",
    mime: str = "image/png",
    size_bytes: int = 1024,
    created_at: datetime | None = None,
    filename: str = "photo.png",
) -> str:
    file_id = str(uuid.uuid4())
    timestamp = created_at or _now()
    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose="message_attachment",
                storage_key=f"tenants/{tenant_id}/quarantine/{file_id}",
                filename=filename,
                declared_mime=mime,
                detected_mime=mime,
                size_bytes=size_bytes,
                sha256=hashlib.sha256(file_id.encode()).hexdigest(),
                status=status,
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=timestamp,
                expires_at=None,
                scan_engine="test" if status in {"ready", "rejected"} else None,
                scan_checked_at=timestamp if status in {"ready", "rejected"} else None,
                error_code=None,
                created_by=created_by,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.commit()
    return file_id


def _list(client, csrf: str, **params: str | int):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return client.get(
        f"{URL}?{query}" if query else URL,
        headers={**ORIGIN, "X-CSRF-Token": csrf},
    )


def _ticket_count(db_engine) -> int:
    with db_engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM download_tickets")).scalar_one()


def test_lists_only_own_ready_outbound(client, db_engine, seed_operator):
    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    own_ids = [
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(-30)),
        _seed_file(
            db_engine,
            tenant_id,
            created_by=actor["member_id"],
            mime="application/pdf",
            filename="invoice.pdf",
            created_at=_now(-10),
        ),
    ]
    # 不可见：非 ready / 入站(created_by NULL) / 白名单外 MIME / 超大小上限
    _seed_file(db_engine, tenant_id, created_by=actor["member_id"], status="scanning")
    _seed_file(db_engine, tenant_id, created_by=None)
    _seed_file(db_engine, tenant_id, created_by=actor["member_id"], mime="text/csv")
    _seed_file(db_engine, tenant_id, created_by=actor["member_id"], size_bytes=10 * 1024 * 1024 + 1)

    response = _list(client, actor["csrf"])
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    body = response.json()["data"]
    assert [row["id"] for row in body] == list(reversed(own_ids))  # created_at DESC
    for row in body:
        assert set(row) == {"id", "filename", "detected_mime", "size_bytes", "created_at"}
        assert "url" not in row and "ticket" not in row
    assert response.json()["page"]["next_cursor"] is None
    assert _ticket_count(db_engine) == 0, "列表不得签发下载票据"


def test_excludes_other_members_and_tenants(
    client, db_engine, seed_operator, make_tenant, make_membership
):
    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    mine = _seed_file(db_engine, tenant_id, created_by=actor["member_id"])
    # files.created_by 有到 memberships 的复合外键，必须用真实成员行。
    other_member = make_membership(
        tenant_id=tenant_id, display_name="D11 其他成员", status="active"
    )
    _seed_file(db_engine, tenant_id, created_by=other_member["id"])
    other_tenant = make_tenant()
    other_tenant_member = make_membership(
        tenant_id=other_tenant["id"], display_name="D11 他租户成员", status="active"
    )
    _seed_file(db_engine, other_tenant["id"], created_by=other_tenant_member["id"])

    response = _list(client, actor["csrf"])
    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()["data"]] == [mine]


def test_keyset_pagination_has_no_duplicates_or_gaps(client, db_engine, seed_operator):
    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    seeded = [
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(-40)),
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(-30)),
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(-20)),
    ]
    first = _list(client, actor["csrf"], limit=2)
    assert first.status_code == 200, first.text
    page1 = first.json()["data"]
    cursor = first.json()["page"]["next_cursor"]
    assert len(page1) == 2 and cursor

    second = _list(client, actor["csrf"], limit=2, cursor=cursor)
    assert second.status_code == 200, second.text
    page2 = second.json()["data"]
    assert second.json()["page"]["next_cursor"] is None
    assert [row["id"] for row in page1 + page2] == list(reversed(seeded))


def test_rejects_malformed_tampered_and_cross_member_cursors(
    client, db_engine, seed_operator, login_in_tenant
):
    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    for offset in (-30, -20, -10):
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(offset))
    good = _list(client, actor["csrf"], limit=1).json()["page"]["next_cursor"]

    assert _list(client, actor["csrf"], cursor="not-a-cursor").status_code == 400
    assert _list(client, actor["csrf"], cursor=good[:-2] + "AA").status_code == 400
    # 超长游标不再被框架判 422：鉴权后统一按 400 INVALID_REQUEST。
    too_long = _list(client, actor["csrf"], cursor="a" * 600)
    assert too_long.status_code == 400
    assert too_long.json()["error"]["code"] == "INVALID_REQUEST"

    other = login_in_tenant(actor["tenant"], login_name="d11-cross")
    cross = _list(client, other["csrf"], cursor=good)
    assert cross.status_code == 400
    assert cross.json()["error"]["code"] == "INVALID_REQUEST"


def test_rejects_non_canonical_spellings_of_a_valid_cursor(
    client, db_engine, seed_operator
):
    """有效游标的等价但非编码器写法也必须 400，不能靠宽松解码蒙过验签。

    这些变体解码出的字节与真游标完全一致（填充 `=`、标准字母表 `+`/`/`），
    宽松的 `base64.urlsafe_b64decode` 会照收——契约要求的是「畸形游标 →
    400 INVALID_REQUEST」，所以只认编码器产出的无填充 Base64URL。
    """

    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    for offset in (-30, -20):
        _seed_file(db_engine, tenant_id, created_by=actor["member_id"], created_at=_now(offset))
    good = _list(client, actor["csrf"], limit=1).json()["page"]["next_cursor"]
    assert good and "=" not in good

    raw = base64.urlsafe_b64decode(good + "=" * (-len(good) % 4))
    standard = base64.b64encode(raw).decode()
    # 标准字母表写法只在确实与规范写法不同时才是一个独立变体。
    variants = {"padded": good + "=", "over-padded": good + "=="}
    if standard != good:
        variants["standard-alphabet"] = standard

    for label, cursor in variants.items():
        response = _list(client, actor["csrf"], cursor=cursor)
        assert response.status_code == 400, (label, response.status_code)
        assert response.json()["error"]["code"] == "INVALID_REQUEST", label

    # 规范写法仍然可翻页，避免把校验写成「一律拒绝」。
    assert _list(client, actor["csrf"], cursor=good).status_code == 200


def test_filters_non_canonical_mime_bytes_before_pagination(
    client, db_engine, seed_operator
):
    """detected_mime 的 ai_ci collation 会吞掉大小写/尾空格变体，列表必须字节精确。

    非规范写法若在 LIMIT 之后才被排除，会先占掉分页名额并让 Literal 反序列化
    500；这里把两条变体写成最新记录，再逐页取，验证「200、只列规范值、不漏项」。
    """

    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    # 两条变体写成最新记录：若过滤发生在 LIMIT 之后，它们会先占掉分页名额。
    _seed_file(
        db_engine, tenant_id, created_by=actor["member_id"],
        mime="IMAGE/PNG", created_at=_now(-10),
    )
    _seed_file(
        db_engine, tenant_id, created_by=actor["member_id"],
        mime="image/png ", created_at=_now(-20),
    )
    legal = [
        _seed_file(
            db_engine, tenant_id, created_by=actor["member_id"],
            mime="image/png", created_at=_now(-30),
        ),
        _seed_file(
            db_engine, tenant_id, created_by=actor["member_id"],
            mime="image/jpeg", created_at=_now(-40), filename="photo.jpg",
        ),
        _seed_file(
            db_engine, tenant_id, created_by=actor["member_id"],
            mime="application/pdf", created_at=_now(-50), filename="doc.pdf",
        ),
    ]
    # 变体确实落库，否则本用例是空跑。
    with Session(db_engine) as session:
        stored = list(session.execute(select(FileRecord.detected_mime)).scalars().all())
    assert stored.count("IMAGE/PNG") == 1 and stored.count("image/png ") == 1, stored

    listed = _list(client, actor["csrf"], limit=100)
    assert listed.status_code == 200, listed.text
    payload = listed.json()["data"]
    assert [row["id"] for row in payload] == legal
    assert all(row["detected_mime"] in MESSAGE_ATTACHMENT_MIMES for row in payload)

    # 逐页取：过滤若发生在 LIMIT 之后，第一页会先被两条变体占满。
    seen: list[str] = []
    cursor = None
    while True:
        page = (
            _list(client, actor["csrf"], limit=1, cursor=cursor)
            if cursor
            else _list(client, actor["csrf"], limit=1)
        )
        assert page.status_code == 200, page.text
        seen.extend(row["id"] for row in page.json()["data"])
        cursor = page.json()["page"]["next_cursor"]
        if cursor is None:
            break
    assert seen == legal, "分页不得漏掉合法项，也不得被变体挤占名额"


def test_requires_messages_send(client, seed_operator):
    actor = seed_operator(codes=("messages.read",))
    response = _list(client, actor["csrf"])
    assert response.status_code == 403


def test_limit_bounds(client, seed_operator):
    actor = seed_operator()
    assert _list(client, actor["csrf"], limit=0).status_code == 422
    assert _list(client, actor["csrf"], limit=101).status_code == 422
