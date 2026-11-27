# 负向覆盖：状态码「验收可用性」口径

- 统计基准：`2448147`；契约权威源 `Service/contracts/openapi.lock.json`。
- **唯一扫描器**：`scripts/check_negative_coverage_status.py`（仓库内，只读）。本文件的数字全部由它生成，不引用第二套口径。
- 目的：区分「契约里声明了某状态码」与「该 operation 运行时真的会返回它」，避免把共享样板继承当覆盖；并固定**门禁分母用哪一个数**。

## 0. 结论（先看这张表）

| 状态 | 声明 op | **可达（门禁分母）** | 已覆盖 | 缺口 | 可作操作级验收门禁？ |
| --- | --- | --- | --- | --- | --- |
| 428 | 40 | **40** | 40 | 0 | **能**（唯一全部可达的码） |
| 401 | 203 | **189** | 45 | 144 | **能，但只算「认证守卫」一档** |
| 403 | 203 | **186** | 77 | 109 | **能，op 级**（权限串各不同） |
| 404 | 203 | **123** | 57 | 66 | **仅这 123 个能**；其余 80 个是声明噪音 |
| 409 | 203 | **87** | 75 | 12 | **仅这 87 个能**；且须分清版本冲突/业务冲突 |
| 422 | 205 | **182** | 54 | 128 | **能，但只当「请求形状」门禁** |

**门禁分母 = 可达数（第二列），不是声明数。** 声明数只用于圈定范围。把 203/203/203 当分母，会把 80 个不可达的 404、116 个不可达的 409 算成「待补用例」，写出来只能是永远绿或永远红的假测试。

## 1. 三级证据模型

| 级 | 含义 | 判据来源 |
| --- | --- | --- |
| **L1 声明** | lock 里该 operation 的 `responses` 含该码 | `openapi.lock.json` |
| **L2 可达** | 该 operation 的运行路径真的会返回该码 | 见 §4 的可达判据 |
| **L3 断言** | 某测试函数里**同一函数**用该 op 的 URL 字面量 + 精确状态断言 | AST 扫描；`status_code == N` 才算，`in {…}` 不算 |

**覆盖 = L2 ∩ L3。** L1 只是范围：`AUTH_ERROR_RESPONSES`（`identity/api.py:50-56`）把 `400/401/403/404/409/500/503/429` 整套挂给所有引用它的路由，`428` 被 G10 注释（`:66-73`）刻意排除——这就是为什么只有 428 的声明数与可达数相等（40/40）。

## 2. 逐码判据

### 2.1 428 `PRECONDITION_REQUIRED`（40 / 40 / 0）
- 可达：唯一 raise 点 `identity/api.py:129`，被 19 个模块、38 处调用。
- 门禁：有效会话 + 写权限 + **不带** `If-Match` → 428；带正确版本 → 非 428（对照）。
- 误判：重复/畸形 `If-Match` → **400** 不是 428；`PATCH` 用例必须用合法 body（否则先吃 422）。

### 2.2 401 `AUTH_REQUIRED`（189 可达 / 45 覆盖 / 144 缺口）
- 可达：认证入口（`_actor`/`_guard`/`_member_context`/`m_actor`/`p_actor`）。
- 门禁：不带有效会话。
- **口径**：这是共享依赖，203 个 op 的 401 用的是同一段代码；按 op 断言可以，但**不许把 203 条 401 当 203 个独立覆盖点计分**——一次摘掉会话依赖会全组一起红，说明它们是同一证据的多次采样。

### 2.3 403 `FORBIDDEN`（186 / 77 / 109）
- 可达：`_require_permission` / `_guard` / `_member_context` 的权限串。
- 门禁：有效会话 + **缺该 op 所需的那个权限**（不能用未登录，那是 401）。
- **口径**：op 级有效——每个 op 的权限串不同，去掉某 op 的权限检查只该红它自己。

### 2.4 404 `NOT_FOUND`（123 / 57 / 66）
- 可达：handler 调用链里存在 `status_code=404`。
- 门禁：按 id 读/改/删类 op + 不存在的 id。
- **不可达的 80 个**（203 − 123）在共享样板里声明了 404 但代码没有 404 分支——**不许为它们写用例**。

### 2.5 409 `CONFLICT` / `VERSION_CONFLICT`（87 / 75 / 12）
- 可达：handler 调用链里存在 `status_code=409`。
- 门禁：写清是哪一类——**版本冲突**（过期 `If-Match` → `VERSION_CONFLICT`，先有 428 前置）或**业务冲突**（唯一键/状态机/解密失败等）。
- **不可达的 116 个**（203 − 87）禁止拿声明当门禁。

### 2.6 422 `VALIDATION_FAILED`（182 / 54 / 128）
- 可达：FastAPI 请求模型校验（受约束参数或 Pydantic body）；纯 `str` 路径参数不算。
- 门禁：合法会话 + 合法权限 + 非法请求形状。
- **口径**：只证明请求形状被校验，不证明业务规则。

## 3. 可执行命令

### 3.1 唯一数字来源（L1/L2/L3）
```bash
cd <repo> && TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py
```
输出即 §0 表；**回归校验：`428` 行必须仍是 `40 40 0`**，被改坏说明共享助手或扫描器被动过。

### 3.2 断言有效性（L3）
同一测试函数内：URL 字面量匹配该 op 路径，且**精确** `status_code == N`。
- `status_code in {400, 428}` **不算**（反例：合并前 `files/test_file_delete_api.py:198`）。
- 动态拼出的 URL 静态扫不到；静态的「未覆盖」是**上界**，只能实跑或 `--junitxml` 补证。

### 3.3 有效性复核（RED）
每条负向用例必须能通过「关掉产生该状态的分支」变红，且破坏点落在该分支上；还原后产品面 0 行。
```bash
git diff --stat -- Service/app   # 必须为空
```
破坏点打在别的分支上（GET 侧、前置 404）不算 RED。

## 4. L2 口径裁定：跳数、跨包、分母

**可达判据（唯一）**：从 handler 出发，按 **import 别名解析**后的调用关系向下 **≤3 跳**，**允许跨文件/跨包**；命中 `status_code=N`（`ServiceError` / `HTTPException` / `Response`）即算可达。守卫另算：认证入口 → 401；`check_csrf` / `_require_permission` / `_guard` → 403；`_if_match_version` → 428/400。
这正是 `scripts/check_negative_coverage_status.py` 的实现，本文件不再维护第二套。

**为什么我第一版给的是 59/49（404/409）——作废**：那一版只看 handler + **一跳** `service.X`，且只认字面量 `service.` 前缀，因此漏了两类：
1. **import 别名**：`job_svc.get_job`、`member_svc.update_member`、`role_svc.update_role`、`tenant_admin.list_domains`、`connection_service.*` 全都没被解析；
2. **≥2 跳**：如 `announcements` 的 404 在 `handler → service.stop_announcement → _locked_row` 的第 2 跳。

**10 条人工链证据**（每个 op 打开代码追到 raise，行号为 `2448147`）：

| 状态 | operation | 链（文件:行） | 跳数 / 跨包 |
| --- | --- | --- | --- |
| 404 | `DELETE /announcements/{id}` | `announcements/api.py:235` → `service.py:540` → `_locked_row:299` → `:312` | 2 跳 / 同包 |
| 404 | `GET /domains` | `platform_tenants_api.py:346` → `tenant_admin.list_domains:335` → `:346` | 1 跳 / 同包跨文件（别名） |
| 404 | `GET /jobs/{job_id}` | `identity/api.py:964` → `job_svc.get_job:132` → `:139` | 1 跳 / 同包跨文件（别名） |
| 404 | `GET /file-downloads/{ticket}` | `files/api.py:88` → `_download_private_file:58` → `:63` | 1 跳 / 同文件 |
| 404 | `DELETE /resource-grants/{grant_id}` | `identity/api.py:1180` → `role_svc.delete_resource_grant:554` → `:563` | 1 跳 / 别名 |
| 409 | `GET /contact-imports/{id}/rows` | `contact_imports/api.py:196` → `service.list_import_rows:673` → `_row_view:638` → `:656` | 2 跳 / 同包 |
| 409 | `PATCH /members/{member_id}` | `identity/api.py:695` → `member_svc.update_member` → `:130` | 1 跳 / 别名 |
| 409 | `PATCH /roles/{role_id}` | `identity/api.py:1077` → `role_svc.update_role:227` → `:192` | 1 跳 / 别名 |
| 409 | `POST /api-tests` | `developer/api.py:101` → `connection_service.create_read_connection_api_test:854` → `:206` | 1 跳 / 别名 |
| 409 | `POST /auth/password-resets/confirm` | `reset_svc.confirm_reset:107` → `:121` | 1 跳 / 别名 |

**10/10 真实可达**，其中 `GET /contact-imports/{id}/rows` 的 409 来自 `_row_view` 的号码快照解密失败（`ImportSecretError` → `STATE_CONFLICT`），不是误报。结论：扫描器的 123/87 是对的，59/49 是漏报。

**分母与人工确认（写死）**：
1. **门禁分母 = 扫描器 reachable**：404=123、409=87、401=189、403=186、422=182、428=40。
2. reachable 是**上界**（文本调用图会把死分支也算进去）：每个要当门禁用的 gap op，必须附一条人工链确认（handler → … → raise 的文件:行）。确认不可达的，从门禁名单剔除并在台账记一行，不动扫描器。
3. 扫描器的 `covered_but_not_reachable`（404=49、409=80）**不进分母、也不抵扣**：它可能是动态 URL 的扫描盲区（保留），也可能是假覆盖（剔除）；逐条人工判，结论写台账。

## 5. 现有批次怎么判

- **后端BE 的 409 批**：有效当且仅当每条都满足「该 op 在 87 个可达名单里」+「RED 打在 409 raise 分支」。断言的 409 若来自继承样板而代码无 409 路径，按本文**无效**，不计覆盖。
- **测试QA2 的 401 批**：有效，但按「共享守卫」计一档；按 op 个数累加会虚增分母。判定：一次摘掉会话依赖，看是否全组一起红——若是，就是同一证据的多次采样。
- **428 批**：40/40/0 已对账，是唯一可当「操作级门禁」的状态。

## 6. 已知噪音与反例

1. `GET /api/v1/announcements` 声明了 404 和 409，但 list 端点两个都不可达——样板继承的典型样本。
2. `AUTH_ERROR_RESPONSES` 含 `400/401/403/404/409/500/503/429`；`428` 被 G10 注释排除，所以只有 428 干净。
3. `files` 的 `status_code in {400, 428}` 曾被当覆盖，实际既没锁 428 也没断言错误码。
4. 静态扫描的「未覆盖」永远是上界（动态 URL）；「已覆盖」是下界（同函数配对 + 精确断言）。
5. 本文件所有数字由 §3.1 命令在 `2448147` 上生成；换 base 必须重跑，不许手改。

## 7. 记账：两版数字的关系

- 第一版（`b92255a` 之前）：404=59、409=49（handler + 一跳 `service.X`，别名盲）——**作废**。
- 本版：404=123、409=87（import 解析、≤3 跳、允许跨包）——与仓库扫描器一致，是**唯一口径**。
- 历史值仍留在 git 历史里；引用时只认本文件的表，不要拿旧值当分母。
