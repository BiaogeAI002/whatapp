"""403 权限门：P 面两格（平台会话 + 平台权限码，perm 类）。

门清单（逐道读过 handler）：

  GET /api/v1/platform-jobs/{id}       platform_jobs/api.py:110-117
      `_actor(request)`（P_SESSION，缺平台会话 → 401）
      → `_require_permission(actor, "platform.jobs.read")`（identity/api.py:175-179）
      → 404 查找。权限门在查找之前：无权者拿不到「某 job 是否存在」的信息。
  GET /api/v1/platform-runtime-logs    runtime_logs/api.py:...（handler 体首两行）
      同一 `_actor` + `_require_permission(actor, "platform.runtime_logs.read")`。

本文件绕开的门：
  * 401：负向 actor 是真实平台成员（`platform_actor_factory` 走
    `platform-auth/login` 202 → `mfa/verify` 200，拿到平台会话），只缺目标码。
  * 422：`{id}` 是合法 UUID；`platform-runtime-logs` 不带受约束参数。
  * 404：两格的正向对照故意用「持码 actor + 不存在的 job id / 空日志目录」，
    证明持码成员越过权限门后才落到 404 / 200，而不是用 200 冒充权限差异。

判据：403 + `code == "FORBIDDEN"` + `message == "权限不足"` + `details is None`。

注：负向 actor 的权限码刻意用 `platform.tenant.update`（另一个 P 面写码），
保证平台会话本身完整、只是权限面不含目标读码。
"""

import uuid

DENIED_MESSAGE = "权限不足"


def test_platform_job_detail_without_jobs_read_is_forbidden(
    client, platform_actor_factory
):
    platform_actor_factory(permissions=("platform.tenant.update",))
    job_id = uuid.uuid4()

    response = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：只换目标码 → 越过权限门，落到「job 不存在」的 404。
    platform_actor_factory(permissions=("platform.jobs.read",))
    allowed = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text


def test_platform_runtime_logs_without_logs_read_is_forbidden(
    client, platform_actor_factory
):
    platform_actor_factory(permissions=("platform.tenant.update",))

    response = client.get("/api/v1/platform-runtime-logs")
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：只换目标码 → 越过权限门，返回 200（空日志目录 → 空列表）。
    platform_actor_factory(permissions=("platform.runtime_logs.read",))
    allowed = client.get("/api/v1/platform-runtime-logs")
    assert allowed.status_code == 200, allowed.text
    assert isinstance(allowed.json()["data"], list), allowed.text
