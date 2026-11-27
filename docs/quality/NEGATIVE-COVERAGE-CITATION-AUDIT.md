# 负向覆盖口径文档：行号与符号引用审计（2026-11-28）

审计对象：`docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md`（163 行）。**该文档归架构Arch；本文件只报不改。**

- 审计基线：`main = 2240542c67948c610dc5fc16e1e093c67e5a426d`。该文档仅在 §4 声明「行号为 `2448147`」，其余正文引用**没有声明绑定提交**——这一点本身就是发现（见 §五）。
- **修正归属与落地状态**：11 条修正由架构Arch 在其本人的文档里完成（tip `855b56855384b5c5086d74f8664770dc1985bc38`，已合入 main `bd8ab43`），并同时补严了 §4 判据措辞（必须追到 `raise` / `return status_code=N`，追到调用点不算）。**本文是审计产出，不复制那份修正表**：下面的「正确目标」是审计当时的证据与建议位置，权威行号以 `docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md`（快照 `@ 3c13a85`）为准；两份文档若再出现差异，改的是它、不是本文。
- 判据（不用「附近有该状态码」代替）：一行算通过，必须**该行本身就是文档所说的东西**——`raise ... status_code=N` 的 raise 语句、`assert ....status_code == N` 的断言行、或 handler/service 的 `def` 行。
- 取数方法：`git show <rev>:<path> | nl -ba` 逐条读；漂移用 `git diff --numstat 2448147 main -- <被引文件>` 判——**0 行差的文件，同一行内容在两个提交上必然相同**，这是下面「是否漂移」列的判据。

## 一、总计

| 项 | 数 |
| --- | --- |
| 被审引用条数 | **48**（正文/逐码判据 17 + §4 人工链 31） |
| 通过 | **37** |
| 错位 | **11** |

**漂移结论**：22 个被引文件中，相对 `2448147` 只有 2 个测试文件有增行——`announcements/test_announcements_api.py` **+35**、`keywords/test_keyword_api.py` **+19**，而这两个文件被引的断言行（`:190`、`:327`）未移动；其余 **20 个文件 0 行差**。所以 11 处错位**不是 main 前进造成的漂移**，是引用当时就落在了非目标行（docstring / 注释 / 参数行 / 路由字面量 / 同文件无关行）。下面 §四 逐条给出两个提交上的实际内容。

## 二、正文与逐码判据（17 条）

| # | 文档引用 | 该行实际内容（main） | 结论 |
| --- | --- | --- | --- |
| 1 | `identity/api.py:50-56` | `AUTH_ERROR_RESPONSES = {…}` 起，含 400/401/403/404/409/500/503 | ✅ |
| 2 | `identity/api.py:66-73` | `PRECONDITION_RESPONSES`（`:67` 起）与 428 排除注释（`:66`） | ✅ |
| 3 | `identity/api.py:129` | `PRECONDITION_REQUIRED, "缺少 If-Match 请求头", status_code=428` | ✅ |
| 4 | `identity/api.py:49` | `M_SESSION = APIKeyCookie(..., auto_error=False)` | ✅ |
| 5 | `identity/api.py:242` | `def _actor(request: Request)` | ✅ |
| 6 | `identity/api.py:245` | `raise service.ServiceError(AUTH_REQUIRED, "未认证", status_code=401)` | ✅ |
| 7 | `identity/api.py:248` | `raise service.ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)` | ✅ |
| 8 | `announcements/service.py:551` | `raise ServiceError(STATE_CONFLICT, "公告版本冲突", status_code=409)` | ✅ |
| 9 | `keywords/service.py:1095` | `raise ServiceError(STATE_CONFLICT, "关键词规则版本冲突", status_code=409)` | ✅ |
| 10 | `test_announcements_api.py:190` | `assert stale.status_code == 409` | ✅ |
| 11 | `test_announcements_api.py:192` | **空行** | ❌ 见 §四-1 |
| 12 | `test_keyword_api.py:327` | `assert stale.status_code == 409` | ✅ |
| 13 | `test_api_key_api.py:66-67` | `response = client.get("/api/v1/api-keys")` + `assert response.status_code == 401` | ✅（完整路径 `developer/test_api_key_api.py`） |
| 14 | `test_quick_replies_api.py:302` | `assert changed_scope.status_code == 422` | ✅ |
| 15 | `test_contacts_api.py:65-67` | `client.get(.../consents)` + `assert … == 404` | ✅ |
| 16 | `test_contacts_api.py:156` | `assert hidden.status_code == 404` | ✅ |
| 17 | `files/test_file_delete_api.py:198` | `assert missing_match.status_code in {400, 428}`（文档正是拿它当「`in {…}` 不算」的反例） | ✅ |

## 三、§4「10 条人工链」（31 条，绑 `2448147`）

除 #11 涉及的两文件外，被引行在 `2448147` 与 main 上逐字相同。

| # | 链（文档原引用） | 该行实际内容 | 结论 |
| --- | --- | --- | --- |
| 18 | `announcements/api.py:235` | `expected_version=_if_match_version(request)` | ✅ |
| 19 | `announcements/service.py:540` | `def stop_announcement(` | ✅ |
| 20 | `announcements/service.py:_locked_row:299` | `def _locked_row(` | ✅ |
| 21 | `announcements/service.py:312` | `if row is None:`（raise 在 `:313`） | ❌ 见 §四-2 |
| 22 | `platform_tenants_api.py:346` | `cursor: str | None = Query(...)` | ❌ 见 §四-3 |
| 23 | `tenant_admin.list_domains:335` | `def list_domains(` | ✅ |
| 24 | `tenant_admin.py:346` | `RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404` | ✅ |
| 25 | `identity/api.py:964` | `data = job_svc.get_job(...)` | ✅ |
| 26 | `jobs.get_job:132` | `def get_job(tenant_id: str, job_id: str)` | ✅ |
| 27 | `jobs.py:139` | `raise ServiceError(RESOURCE_NOT_FOUND, _JOB_NOT_FOUND_MSG, status_code=404)` | ✅ |
| 28 | `files/api.py:88` | `def download_private_file(...)` | ✅ |
| 29 | `files/api.py:_download_private_file:58` | `def _download_private_file(...)` | ✅ |
| 30 | `files/api.py:63` | `download = authorize_private_file_download(` | ❌ 见 §四-4 |
| 31 | `identity/api.py:1180` | `_require_permission(actor_view, "resource_grants.delete")` | ❌ 见 §四-5 |
| 32 | `role_svc.delete_resource_grant:554` | `:553` 是 def，`:554` 是 docstring | ❌ 见 §四-6 |
| 33 | `roles.py:563` | `raise ServiceError(RESOURCE_NOT_FOUND, _GRANT_NOT_FOUND_MSG, status_code=404)` | ✅ |
| 34 | `contact_imports/api.py:196` | `rows, next_cursor = service.list_import_rows(` | ✅ |
| 35 | `contact_imports/service.py:673` | `def list_import_rows(` | ✅ |
| 36 | `contact_imports/service.py:_row_view:638` | `def _row_view(` | ✅ |
| 37 | `contact_imports/service.py:656` | `status_code=409,` | ✅ |
| 38 | `identity/api.py:695` | `def patch_member(` | ✅ |
| 39 | `member_svc.update_member` | **该符号不存在** | ❌ 见 §四-7 |
| 40 | `members.py:130` | `VERSION_CONFLICT,` | ❌ 见 §四-8 |
| 41 | `identity/api.py:1077` | `data = role_svc.update_role(` | ✅ |
| 42 | `roles.update_role:227` | `def update_role(` | ✅ |
| 43 | `roles.py:254-259` | 区间含 `:254` 的 404 raise 与 `:256-259` 的 409 raise | ✅（区间混两码，建议注明 409 取 `:256-259`） |
| 44 | `developer/api.py:101` | `"/api-tests",`（路由字面量） | ❌ 见 §四-9 |
| 45 | `connections/service.py:854` | `def create_read_connection_api_test(` | ✅ |
| 46 | `connections/service.py:206` | `conditions.append(BusinessConnection.status == status)` | ❌ 见 §四-10 |
| 47 | `password_reset.confirm_reset:107` | `def confirm_reset(token: str, new_password: str)` | ✅ |
| 48 | `password_reset.py:121` | `# 未命中再查行定性：已消费 409、过期 410…`（注释） | ❌ 见 §四-11 |

## 四、11 条错位的逐条证据（每条：文档原文 → 该行在绑定 SHA 上是什么 → main 上是什么 → 正确目标）

「漂移?」列的依据：该文件 `git diff --numstat 2448147 main` = 0 行，则两提交同一行内容必然相同，即**引用当时就错**。

**1. `test_announcements_api.py:192`**
- 文档原文：「现有 409 只在 PATCH `test_announcements_api.py:190`，DELETE 只跑过正确版本 `:192`」
- `2448147:192` → **空行**（实测）；main:`192` → **空行**
- 正确目标：DELETE 用正确版本在 `:193-196`，其 `assert stopped.status_code == 204` 在 `:197`
- 漂移？否——两个提交上都是空行（该文件虽 +35 行，但增行在被引位置之后）

**2. `announcements/service.py:312`**
- 文档原文：`_locked_row:299` → `:312`
- 两提交 `:312` 均为 `if row is None:`
- 正确目标：404 raise 在 `:313`
- 漂移？否（该文件 0 行差）

**3. `platform_tenants_api.py:346`**
- 文档原文：`platform_tenants_api.py:346` → `tenant_admin.list_domains:335` → `:346`
- 两提交 `:346` 均为 `cursor: str | None = Query(default=None, max_length=1024)`
- 正确目标：handler `get_my_domains` 定义在 `:343`，`tenant_admin.list_domains(...)` 调用在 `:352`
- 漂移？否

**4. `files/api.py:63`**
- 文档原文：`files/api.py:88` → `_download_private_file:58` → `:63`
- 两提交 `:63` 均为 `download = authorize_private_file_download(`
- 正确目标：404 raise 在 `files/downloads.py:65`（同文件另见 `:74`）
- 漂移？否

**5. `identity/api.py:1180`**
- 文档原文：`identity/api.py:1180` → `role_svc.delete_resource_grant:554` → `:563`
- 两提交 `:1180` 均为 `_require_permission(actor_view, "resource_grants.delete")`
- 正确目标：handler `delete_resource_grant` 定义 `:1176`，真正的 service 调用在 `:1182`
- 漂移？否

**6. `role_svc.delete_resource_grant:554`**
- 两提交 `:553` = `def delete_resource_grant(...)`，`:554` = docstring
- 正确目标：`:553`（`:563` 的 404 raise 本身是对的）
- 漂移？否

**7. `member_svc.update_member`（无行号）**
- `git grep "def update_member" 2448147 -- 'Service/app/modules'` → **无命中**；main 同样无命中
- 正确目标：`identity/services/members.py:225` `def patch_member(`（别名 `member_svc` = `members` 是对的，函数名错）
- 漂移？否——两个提交上都不存在该符号

**8. `members.py:130`**
- 两提交 `:130` 均为 `VERSION_CONFLICT,`
- 正确目标：`_require_version` 定义 `:126`、raise 起点 `:129`、`status_code=409` 在 `:132`；建议写 `:126-132` 或 `:132`
- 漂移？否

**9. `developer/api.py:101`**
- 两提交 `:101` 均为 `"/api-tests",`（路由装饰器里的路径字面量）
- 正确目标：handler `create_api_test` 定义 `:107`，调用 service 在 `:111`
- 漂移？否

**10. `connections/service.py:206`**
- 两提交 `:206` 均为 `conditions.append(BusinessConnection.status == status)`——与该 op 的 409 无关
- 正确目标：`create_read_connection_api_test` 的 409 raise 在 `:867`
- 漂移？否

**11. `password_reset.py:121`**
- 两提交 `:121` 均为注释（`# 未命中再查行定性：已消费 409、过期 410 TOKEN_EXPIRED、未知 404 分开报`）
- 正确目标：409 raise 在 `:133`
- 漂移？否

## 五、审计发现的两条口径问题（供改文档时一并处理）

1. **正文 17 条引用没有绑定提交**：文档只在 §4 写了「行号为 `2448147`」，§1/§2 里的 `identity/api.py:129`、`announcements/service.py:551` 等没有说明是哪个提交的 129。以后行号一变，读者无法判断「当时对不对、现在还算不算」。
2. **一条链的终点不是 raise**：#4 与 #30 都停在「调用」上（`authorize_private_file_download(...)`），而 §4 自己写的规则是「每个 op 追到 raise」。要么把终点补到 `downloads.py:65`，要么把规则改成「追到 raise 或明确的守卫调用」。

## 六、复核命令（可重跑）

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
# 单条：两个提交上同一行的原文
git show main:Service/app/modules/identity/api.py | nl -ba | sed -n '129p'
git show 2448147:Service/app/modules/identity/api.py | nl -ba | sed -n '129p'
# 漂移：0 行差 ⇒ 同一行内容必然相同
git diff --numstat 2448147 main -- Service/app/modules/identity/api.py
```

## 七、边界

- 本文件是一次审计快照，绑 `main@2240542`；main 前进后行号会再漂，引用前重跑第六节命令。
- 只核「行号/符号是否指向文档所称的东西」，**不评**可达/不可达的业务判断，也未重跑扫描器。
- **未修改** `NEGATIVE-COVERAGE-STATUS-CRITERIA.md`：那份归架构Arch。改动归属（他改，或授权我改这 11 条）请先在群里定，避免两边各写一套。
