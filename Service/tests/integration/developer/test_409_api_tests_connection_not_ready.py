"""409 负向：`POST /api/v1/api-tests` —— 连接存在但当前不可执行只读测试。

触发点（服务层，唯一 409 出处）：

    Service/app/modules/connections/service.py:866-867
        if connection.status != "active" or not connection.external_business_id:
            raise ServiceError(STATE_CONFLICT, "连接当前不可执行只读测试", status_code=409)

先决条件都在 409 之前：M 会话、`api_keys.read`（mutation）+ `connections.read`、MFA 已验证；
连接不存在时先撞 404
（`test_f0803a_read_connection_job.py::test_read_connection_job_is_tenant_scoped`）。
所以本文件只让「状态不满足」这一个条件不成立，其余全合法。

写法约束：URL/JSON 写在调用点；每格配一条正控（同形状、active 且有 external_business_id → 202），
证明 409 来自状态门而不是身份/权限/路由。
"""

from sqlalchemy import text


def _headers(csrf: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf}


def _create_api_test(client, actor: dict, connection_id: str):
    return client.post(
        "/api/v1/api-tests",
        json={"connection_id": connection_id, "scenario": "read_connection"},
        headers=_headers(actor["csrf"]),
    )


def test_api_tests_on_disabled_connection_is_409(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE business_connections SET status = 'disabled' "
                "WHERE id = UNHEX(REPLACE(:connection_id, '-', ''))"
            ),
            {"connection_id": connection["id"]},
        )

    response = _create_api_test(client, actor, connection["id"])

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "STATE_CONFLICT", payload
    assert payload["error"]["message"] == "连接当前不可执行只读测试", payload
    assert payload["error"]["details"] is None, payload
    assert "data" not in payload, payload


def test_api_tests_without_external_business_id_is_409(
    client,
    developer_operator,
    make_developer_connections,
    db_engine,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE business_connections SET external_business_id = '' "
                "WHERE id = UNHEX(REPLACE(:connection_id, '-', ''))"
            ),
            {"connection_id": connection["id"]},
        )

    response = _create_api_test(client, actor, connection["id"])

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "STATE_CONFLICT", payload
    assert payload["error"]["message"] == "连接当前不可执行只读测试", payload


def test_api_tests_on_active_connection_is_accepted_positive_control(
    client,
    developer_operator,
    make_developer_connections,
):
    actor = developer_operator(codes=("api_keys.read", "connections.read"))
    connection = make_developer_connections(actor["tenant"]["id"], count=1)[0]

    response = _create_api_test(client, actor, connection["id"])

    assert response.status_code == 202, response.text
    assert response.json()["data"]["kind"] == "api_test_read_connection"
