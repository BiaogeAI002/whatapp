"""403 负向覆盖：file-downloads 两格（GET 下载 / HEAD 探测）的**业务** 403。

这两格的 403 不是权限门，而是下载票据的主体绑定：
`files/downloads.py:376-385` 在
`subject_type != "member" or subject_id != 当前成员 or auth_session_id != 当前会话`
时抛 `DOWNLOAD_SUBJECT_MISMATCH` + `"下载身份与会话不匹配"` + 403，
且这段判定**先于**同一函数后面的权限策略校验（`:396-415`，那条抛的是
`"下载权限已失效"`）——两句话文案不同，正好用来证明命中的是哪一道门。

负向 actor 特意用**有 `files.read`、同租户**的成员（不是无权限 actor）：
票据真实、租户正确、权限齐全，唯一不匹配的是下载主体。
如果换成无权限 actor，就会命中 `"下载权限已失效"`，测到的仍是 perm 类，不是 biz 类。

顺序：先用**出票人本人**打一次 200 作为反证，再切到另一个成员打同一张票据得 403。
反证必须放在前面——票据绑定的是出票时的 `auth_session_id`，切走再切回来会话已换，
本人也会失配，先后颠倒就测不出"业务门"这件事了。

注：本文件的 403 断言校验 `message == "下载身份与会话不匹配"`——
**依赖用户可见文案，改文案时同步改这里**。

票据 token 是响应里来的动态值，但请求路径写成**字面前缀 + f-string**
（`f"/api/v1/file-downloads/{ticket}"`）：负向覆盖扫描器只认得出这种形态，
把它先赋给变量（`client.get(url, ...)`）会整格漏记——实测同一棵树上前者记 2 格、
后者记 0 格。这和第 16 格、3 码那两批「工具看不见」是同一类问题。
"""

import uuid

from app.modules.identity import security as sec
from tests.integration.files.conftest import FILE_PERMISSIONS, ORIGIN, _seed_role

DENIED_CODE = "DOWNLOAD_SUBJECT_MISMATCH"
DENIED_MESSAGE = "下载身份与会话不匹配"
PASSWORD = "file-password-123"


def _other_full_permission_member(
    client, db_engine, make_user, make_membership, tenant: dict
) -> dict:
    """同租户、同 `FILE_PERMISSIONS` 的另一个成员：权限面与出票人一致，只有下载主体不同。

    刻意不用 `reader`（只有 `files.read`）：短掉主体校验后会撞同一函数后面的
    权限策略门（文案「下载权限已失效」），那是第二道 403，RED 会落在它身上，
    而不是落在这格要验的主体门上。
    """
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    login_name = f"dl-other-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _seed_role(db_engine, tenant["id"], member_id=member["id"], codes=FILE_PERMISSIONS)
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant["code"], "username": login_name, "password": PASSWORD},
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return {"member_id": member["id"], "csrf": csrf}


def _issue_ticket(client, actor: dict, file_id: str) -> str:
    issued = client.post(
        f"/api/v1/files/{file_id}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    )
    assert issued.status_code == 200, issued.text
    url = issued.json()["data"]["ticket_url"]
    assert url.startswith("/api/v1/file-downloads/"), url
    return url


def _assert_subject_mismatch(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == DENIED_CODE, error
    assert error["message"] == DENIED_MESSAGE, error
    assert error["details"] is None, error


def test_private_file_download_rejects_other_member_session(
    client, file_setup, ready_file_factory, make_user, make_membership
):
    content = b"name,phone\nAlice,+8613800138000\n"
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=content)
    url = _issue_ticket(client, admin, file_id)
    ticket = url.rsplit("/", 1)[-1]

    # 反证：出票人本人、同一会话取票 → 200 且内容一致
    allowed = client.get(f"/api/v1/file-downloads/{ticket}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.content == content

    # 负向：同租户、**同 FILE_PERMISSIONS** 的另一个成员——权限面与出票人完全一致，
    # 唯一不匹配的是下载主体；短掉主体校验它会拿到 200，所以这一格只可能来自主体门。
    db_engine = file_setup["db_engine"]
    other = _other_full_permission_member(
        client, db_engine, make_user, make_membership, file_setup["tenant"]
    )
    assert other["member_id"] != admin["member_id"]
    denied = client.get(f"/api/v1/file-downloads/{ticket}", headers=ORIGIN)
    _assert_subject_mismatch(denied)


def test_private_file_download_head_rejects_other_member_session(
    client, file_setup, ready_file_factory, make_user, make_membership
):
    content = b"name,phone\nBob,+8613900139000\n"
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=content)
    url = _issue_ticket(client, admin, file_id)
    ticket = url.rsplit("/", 1)[-1]

    # 反证：HEAD 由出票人本人发起 → 200（FileResponse 只回头）
    allowed = client.head(f"/api/v1/file-downloads/{ticket}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text

    db_engine = file_setup["db_engine"]
    other = _other_full_permission_member(
        client, db_engine, make_user, make_membership, file_setup["tenant"]
    )
    assert other["member_id"] != admin["member_id"]
    denied = client.head(f"/api/v1/file-downloads/{ticket}", headers=ORIGIN)
    # HEAD 响应不带实体（RFC 9110）：403 只能从状态码判，`message` 在这里取不到。
    # 所以 HEAD 这格的断言是「状态码 + 空体」，文案断言只在 GET 那格成立；
    # 两道门里头的顺序由 GET 那格的 `DOWNLOAD_SUBJECT_MISMATCH` 文案证明。
    assert denied.status_code == 403, denied.text
    assert denied.content == b"", denied.content
