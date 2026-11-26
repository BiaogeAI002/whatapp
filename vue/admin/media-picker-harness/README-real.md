# 真后端联调（real 模式）

`run.mjs` 默认用 `api-stub.ts`。把 `HARNESS_REAL=1` 打开后，页面走 `real.html` + `main-real.ts`：
真实 `@wa/api-client`、真实登录与 CSRF/cookie、真实列表/发送，经 Vite 代理打 `127.0.0.1:8100`
（`x-wa-origin-host` 保留 Origin，满足后端 `same_origin`；不改产品配置）。

## 前置

- MySQL 8.4（`docker compose -f infra/compose.yml up -d`，容器 `infra-mysql-1`）
- `Service/.venv`（`uv sync --locked`）
- Node 22+、Chrome（同仓库 harness README）
- 空库一个；**跑完即 DROP**

## 一条龙（手动按序；全部在串行窗口内）

```bash
# 1) 唯一后缀的专库
DB=wa_picker_e2e_$(date +%s)_test
docker exec infra-mysql-1 mysql -uroot -proot -e "CREATE DATABASE $DB CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"

# 2) 迁移 + 种子（种子在 Service 目录内跑，import app.*）
cd Service
export DATABASE_URL="mysql+pymysql://root:root@127.0.0.1:3306/$DB"
.venv/bin/alembic upgrade head
SEED_OUT=$(.venv/bin/python ../vue/admin/media-picker-harness/seed_media_picker.py)
echo "$SEED_OUT"    # {"tenant_code":"picker-e2e","username":"picker","password":"correct-password-123",...}

# 3) 起后端（另一个终端/后台任务）
.venv/bin/uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100

# 4) 跑真实浏览器验收
cd ../vue/admin
HARNESS_REAL=1 \
HARNESS_TENANT_CODE=picker-e2e \
HARNESS_USER=picker \
HARNESS_PASSWORD=correct-password-123 \
HARNESS_OUT=/tmp/picker-real-result.json \
node media-picker-harness/run.mjs

# 5) 清库（并确认 0）
cd ../..
docker exec infra-mysql-1 mysql -uroot -proot -e "DROP DATABASE $DB"
docker exec infra-mysql-1 mysql -uroot -proot -N -e "SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='$DB'"
```

## 种子内容（`seed_media_picker.py`）

tenant + user/member + 角色权限（`messages.read/send`、`files.write`、`conversations.update`、
`connections.read`、`members.read`）、evolution provider（`send_media=supported`）、active connection、
contact、conversation + 一条可信入站文本（回复依据）、messages 额度桶，以及 **23 条 ready
`message_attachment`**（jpeg/png/webp/pdf 规范 MIME）。默认 `limit=20` → 首页 20、第二页 3。

## real 断言（14 条）

登录成功；首页 20 条且 `limit=20` 无 cursor；出现「加载更多」；服务端游标严格无填充
Base64URL；第二次请求**原样回用**该游标；第二页追加到 23 条且不再有更多；点「使用」进暂存、
`createFileUploadIntent` 0 次；发送按钮可用；`sendConversationMedia` 返回 `kind=media`、
`status=queued`（真实 202）；`file_id` 等于库中首条附件 id；上传/完成接口 0 次；发送后重载
会话能看到媒体消息。

## 边界

- 用的是真实 HTTP + 真实 MySQL，但不是端到端产品验收：不跑 worker、不连 provider。
- 该模式**不在 CI**，需要本地起库与服务。
