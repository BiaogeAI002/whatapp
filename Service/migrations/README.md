# Service/migrations/

## 目录作用

Alembic 迁移目录（`Service/alembic.ini` 的 `script_location = migrations`）。`env.py` 从 `DATABASE_URL` 建连并以 `Base.metadata` 为 autogenerate 比对目标，`versions/` 记录身份域物理 DDL 与部署种子。迁移是验证模型的唯一建表路径（测试同样走它，不用 `create_all`），CI 与 `make check-db` 均执行 up→down→up 往返演练。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `env.py` | 读取 `Settings()` 注入 `sqlalchemy.url`（缺 `DATABASE_URL` 即 RuntimeError）；import identity 模型注册进 `Base.metadata` 供 autogenerate 比对；支持 offline/online 两种执行 |
| `script.py.mako` | `alembic revision` 生成新修订的模板（revision/down_revision/upgrade/downgrade 骨架） |
| `versions/91fc1cc2c8c1_baseline.py` | T01 空基线：upgrade/downgrade 均为 pass，是往返演练的回落点 |
| `versions/8aac98ab750a_t02_identity_base.py` | rev2：19 张身份表（G 表先建、T 表带复合 FK 后建）+ 部署种子（权限字典/平台角色/角色权限/菜单） |
| `versions/4f3a2c91d6e8_t02_identity_contract_alignment.py` | rev3：DOC03 对齐——计数列转 unsigned、邀请 `role_ids` 转 JSON、组织单根 `root_key` 计算列+唯一约束、MFA 信封改 ascii_bin，升降级均带数据预检 |
| `versions/9a5b6d3019aa_auth_failure_counters.py` | rev4（当前 head）：`auth_failure_counters` 登录失败节流表，`scope+identity_hash` 复合主键 |
| `versions/b3e16f1a2c45_dec05_api_request_retention.py` | rev16：为 `api_requests(created_at,id)` 增加跨租户有界清理索引 |
| `versions/c4f7a9b1d2e3_dec05_domain_retention.py` | rev17：为身份、支持、审计和关键词终态清理增加 terminal time + id 索引 |
| `versions/d5a8b0c2e4f6_f0701a_web_support_core.py` | rev18（当前 head）：网站客服会话、消息、成员独立 view 与三项 M 权限/菜单 |

## 必要流程

```bash
cd Service
export DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test

# 单向升级 / 往返演练（CI 与 make check-db 的同序三步）
uv run alembic upgrade head
uv run alembic downgrade 91fc1cc2c8c1
uv run alembic upgrade head

# 零漂移核验：模型与 head 无未导出差异才允许提交
uv run alembic check

# 新修订：先建/改模型，再 autogenerate（down_revision 指向当前 head）
uv run alembic revision --autogenerate -m "<业务说明>"
uv run alembic check && uv run alembic upgrade head

# 落库后抽查种子与表（容器名见 docker ps）
docker exec infra-mysql-1 mysql -uroot -proot wa_local_test \
  -e "SELECT COUNT(*) FROM permissions; SELECT COUNT(*) FROM menus;"
```

## 开发指导规范

- 迁移必须可逆：新修订的 `downgrade` 写对称 DDL；rev2 的"全删式回滚"只适用于首个业务修订，后续不得沿用。
- 每引入一个业务域，须在 `env.py` import 其 `models` 注册进 metadata，否则 autogenerate 会把未注册的表误报为删表。
- 数据预检必须放在第一条 MySQL DDL 之前：DDL 隐式提交，跑到一半失败无法回滚，预检失败要整批终止。
- 提交前先跑 `alembic check` 到零漂移（"No new upgrade operations detected"），模型改了不补迁移不得合入。
- ruff 显式排除 `migrations`（`pyproject.toml` 的 `extend-exclude`），但迁移逻辑须被 `tests/unit/migrations/test_migration_guards.py` 的预检用例覆盖。
- 迁移需要真实 `DATABASE_URL`，`env.py` 不猜默认库地址；开发/测试 schema 必须以 `_test` 结尾（`make check-db` 断言）。

## 业务逻辑

- 种子随 rev2 的 data migration 落库并带 `version`：**23 条权限**（5 条 `platform.*` P 面 + 18 条 M 面）、**1 个** `platform_admin` 平台角色、**5 条**角色权限映射（把 5 条 P 面权限授给该角色）、**4 个** M 菜单（dashboard/members/organizations/roles）；`downgrade` 回滚时随表删除，up 后可重复执行。
- 首个平台管理员（首 P）不进迁移：由 `scripts/bootstrap_platform_admin.py` 经运维批准初始化，迁移只提供角色与权限字典。
- rev2 逆依赖序删表：先删引用方（会话/授权关系），再删被引用方（成员/角色/租户）。
- rev3 升级前校验负计数、非法 `role_ids` JSON、跨租户/缺失组织、每租户多根组织、明文 MFA 信封；降级前校验计数超有符号 INT 上限与字符串超长——任一命中即在首条 DDL 前抛错终止。
- rev4 的节流表按 `scope+identity_hash` 计失败并记 `locked_until`：不论账号是否存在都计数，防止用锁定行为探测账号存在性。
- rev16 只增加 DEC05 清理索引；清理程序按 `(created_at,id)` 领取有限批次并用 tenant+id 复合键删除，严格保留 cutoff 边界行。
- rev17 按 `expires_at/updated_at/consumed_at/revoked_at/matched_at` 等真实终态时间增加索引，不按 `created_at` 猜测记录是否过期；索引末列均为 `id`，保证有界批次有稳定次序。
- rev18 建立 F07.01-A 管理端三表；publication_id/visitor_session_id 暂不建公开域 FK，由 F07.01-B/T09 回填并收紧。
- up→down→up 往返的意义：证明回滚链路真实可用，且种子与 DDL 在重复升级后语义一致（只跑 up 测不出不可逆迁移）。
