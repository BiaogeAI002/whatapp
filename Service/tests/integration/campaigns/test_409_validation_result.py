"""409：读取活动验证结果时的状态冲突（409 八格里唯一能从产品路径构造的格）。

409 出处（`app/modules/campaigns/service.py:560-569`，三条同码不同文案，顺序即判定顺序）：

  1. `:560-561` 验证作业尚未成功完成 —— 本用例走这条；
  2. `:562-567` 验证结果已因活动变化失效（campaign 版本/配置哈希/验证哈希与结果行不一致）；
  3. `:568-569` 验证结果已过期。
三者都在「取行成功之后」，所以先 404（`campaign_validations` 行不存在）后 409，
与 `get_validation` 的取行顺序一致。

构造（全部走产品 API，不 mock、不直改状态）：

  editor `POST /campaigns/{id}/validate`（`If-Match` + `Idempotency-Key`）→ 202，
  此时 `campaign_validations` 行已落库、`JobRun.status == "pending"`；
  **不跑** `process_next_campaign_validation()`；
  reader `GET /campaigns/{id}/validations/{validation_id}` → 409「验证任务尚未成功完成」。

反证：同一 actor、同一 URL，跑完 worker（job → succeeded）后再取 → 200，
证明 409 来自作业状态而不是权限/取行/参数。

`validation_id` 从 `campaign_validations` 行读取：产品响应只回 `JobView`
（`resource_id` 是 campaign），不回验证结果 id——这一点与 403 用例里的取法一致。

锚点：`campaigns/service.py:560-561`（`if job is None or job.status != "succeeded":`，
全文件命中 1 处）。另两条同码文案各自唯一，RED 时须带各自的 raise 行，不能只摘
`status_code=409`（全文件多处）。
"""

import uuid

from sqlalchemy import text

from app.modules.campaigns.validation import process_next_campaign_validation
from tests.integration.campaigns.test_403_campaigns import _create_campaign, _headers

ORIGIN = {"Origin": "http://testserver"}
CONFLICT_MESSAGE = "验证任务尚未成功完成"

_HEX_UUID = (
    "LOWER(CONCAT_WS('-',SUBSTR(HEX(id),1,8),SUBSTR(HEX(id),9,4),"
    "SUBSTR(HEX(id),13,4),SUBSTR(HEX(id),17,4),SUBSTR(HEX(id),21)))"
)


def _validation_id(db_engine, campaign_id: str) -> str:
    with db_engine.connect() as connection:
        return connection.execute(
            text(
                f"SELECT {_HEX_UUID} FROM campaign_validations "
                "WHERE campaign_id=UNHEX(REPLACE(:cid,'-',''))"
            ),
            {"cid": campaign_id},
        ).scalar_one()


def test_pending_validation_result_is_409(client, campaign_setup, db_engine):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    campaign = _create_campaign(client, editor, campaign_setup)
    queued = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(
            editor,
            key=f"campaign-409-validate-{uuid.uuid4().hex[:12]}",
            version=campaign["version"],
        ),
    )
    assert queued.status_code == 202, queued.text
    validation_id = _validation_id(db_engine, campaign["id"])

    campaign_setup["switch"](campaign_setup["reader"])
    pending = client.get(
        f"/api/v1/campaigns/{campaign['id']}/validations/{validation_id}",
        headers=ORIGIN,
    )
    assert pending.status_code == 409, pending.text
    payload = pending.json()
    assert payload["error"]["code"] == "STATE_CONFLICT", payload
    assert payload["error"]["message"] == CONFLICT_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 反证：跑完 worker 后同一请求 → 200（验证结果可读），确认 409 来自作业状态。
    assert process_next_campaign_validation() is True
    done = client.get(
        f"/api/v1/campaigns/{campaign['id']}/validations/{validation_id}",
        headers=ORIGIN,
    )
    assert done.status_code == 200, done.text
    assert done.json()["data"]["id"] == validation_id
