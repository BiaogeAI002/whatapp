# Service/scripts/

## 目录作用

后端运维与门禁脚本目录，全部以 `cd Service && uv run python scripts/<file>` 方式执行。承载覆盖率门禁判定、OpenAPI 契约锁工件导出、平台管理员一次性初始化与 MFA 加密信封轮换四类入口；均为命令行可直接调用的脚本，不被 `app/` 运行时 import。契约导出与覆盖率判定同时被 `Makefile`、CI 复用，是本地与流水线的同一把尺子。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `check_coverage.py` | 读取 pytest-cov JSON 报告，按独立阈值（默认 80.0）判定 line 与 branch 覆盖率，打印两项百分比或以退出码 1 报缺项 |
| `coverage_gate.py` | 覆盖率门禁核心：校验 totals 必备字段、分别比较 line/branch 与阈值，失败抛 `CoverageGateError`；纯标准库，供 unit 测试直接 import |
| `export_openapi.py` | 以 `app_env=test` 装配应用，把运行时 OpenAPI 写入锁定工件 `Service/contracts/openapi.lock.json`（键排序、非 ASCII 保留） |
| `bootstrap_platform_admin.py` | 授权运维一次性初始化平台管理员：隐藏输入密码，单事务创建主体+成员关系+`platform_admin` 角色绑定+enrollment 挑战，输出挑战 ID |
| `rotate_mfa_secrets.py` | 转发 `rotate_mfa_secrets_cli()`：批量重封装 MFA 信封到当前密钥，打印轮换量与剩余量 |
| `verify_ciphertext_keys.py` | 转发 `ciphertext_preflight_cli()`：只读采样试解三张密文表（导入号码快照、出站收件人快照、通知载荷），打印采样数与失败数 |
| `bootstrap_tenant_role_permissions.py` | REV-014 受控部署入口：为现有租户角色幂等追加已注册权限，失效受影响成员旧会话并写 system actor 平台审计 |
| `purge_api_requests.py` | 按 DEC05 90 天默认值分批清理原始 API 请求观测，可限制每批和单次运行批数 |
| `purge_dec05_retention.py` | DEC05 统一运维入口：按身份 30 天、支持 90 天、审计 365 天、关键词 hit/scan 90 天分批清理；支持单域、all 和 dry-run |

## 必要流程

```bash
cd Service

# 覆盖率门禁（pytest 产出 JSON 之后执行；CI 与 make check-db 同口径）
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --cov-report=json:coverage.json
uv run python scripts/check_coverage.py coverage.json
uv run python scripts/check_coverage.py coverage.json --threshold 80.0

# 契约变更后重导出锁工件（仓库根等价入口：make export-contract）
uv run python scripts/export_openapi.py

# 平台管理员初始化（无公开 bootstrap API；密码经 getpass，不进 argv 与日志）
uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维

# MFA 密钥轮换：反复执行直至 remaining 归零，之后才可移除旧密钥
uv run python scripts/rotate_mfa_secrets.py

# 换 SIGNING_SECRET/SECRET_KEY 前后各跑一次：两次都必须 failed=0，
# 否则还有用旧后备值加密的历史密文，下线旧值即永久读废。
uv run python scripts/verify_ciphertext_keys.py --sample-size 50

# T06 首次授权：六个 --permission 参数均可重复传入，角色须已存在
uv run python scripts/bootstrap_tenant_role_permissions.py --tenant acme --role admin \
  --permission quick_replies.read --permission quick_replies.write \
  --permission keyword_rules.read --permission keyword_rules.write \
  --permission keyword_hits.read --permission keyword_scan.run

# 每次最多清理 10 批，每批 1000 行；边界日数据保留
uv run python scripts/purge_api_requests.py --retain-days 90 --batch-size 1000 --max-batches 10

# 其余 DEC05 域：先用 dry-run 查看各表候选数，再按域执行
uv run python scripts/purge_dec05_retention.py --domain all --batch-size 1000 --max-batches 10 --dry-run
uv run python scripts/purge_dec05_retention.py --domain identity --batch-size 1000 --max-batches 10

uv run ruff check scripts
```

## 开发指导规范

- 本目录脚本只依赖 Python 标准库与 `app/` 内部模块，不引入第三方依赖：`coverage_gate`/`check_coverage` 必须保持可被 unit 测试离线 import。
- 覆盖率失败统一走 `check_coverage.py`（退出码 1、缺项打 stderr），不要在别处另写一份门槛逻辑。
- 运维类脚本的退出码要稳定可判：bootstrap 脚本 0=成功、2=配置/环境错误、3=业务拒绝；`rotate_mfa_secrets_cli` 0=剩余归零、2=仍有剩余需重跑；`ciphertext_preflight_cli` 0=全部可解、1=有不可解行（服务仍可运行，但历史数据读不出）、2=配置或数据库错误；清理脚本 0=成功、2=失败。
- `purge_dec05_retention.py` 的 dry-run 每个所选域只模拟一个批次；实跑最多执行 `--max-batches` 批并在空批停止。关键词规则版本固定至少 365 天，`--retain-days` 只覆盖所选域的主要保留期。
- 密码、密钥等机密只经隐藏输入或环境注入，禁止出现在命令行参数与日志输出里。
- 改动契约相关代码后必须重跑 `export_openapi.py`，并让 `tests/integration/contracts/test_openapi_lock.py` 复核，禁止手改锁工件。
- `ruff`/`mypy` 口径覆盖本目录（`uv run ruff check app tests scripts`）。

## 业务逻辑

- `verify_ciphertext_keys` 是 **只读 preflight**，不是启动自检：Arch 裁定 boot 不试解密文（空表或连不上会误判，还会污染生产启动路径）。三处 AESGCM 信封（导入号码、出站收件人快照、通知载荷）错 key 一律 fail-safe 不崩不误发，代价是数据静默不可读——所以换 key 前后各跑一次，采样 `failed=0` 才允许下线旧值。采样通过不代表全表通过，长尾老数据仍需按需加大 `--sample-size`。

- 覆盖率门禁把 line 与 branch 分开与 80% 比较：branch 不足即使 line 过关也失败——历史上曾出现 line 91.79% 而 branch 70.20% 的单项失败，合并口径会掩盖它。
- `export_openapi` 导出的锁工件是前端 `@wa/api-client` 生成类型的唯一来源，保证客户端与后端契约同批演进。
- 平台管理员初始化刻意做成 CLI 而非公开 API：首 P 必须经运维批准创建，公开接口不可自提升；角色缺省 `platform_admin`，邮箱已存在时业务拒绝且零写入，供恢复的 enrollment 挑战 5 分钟单次有效。
- `rotate_mfa_secrets` 按批处理 `users` 与 `auth_challenges` 两张表的信封：缺旧密钥或信封损坏的行跳过并计入 remaining（不让单行卡死整批），剩余非零时退出码 2，提示继续执行直到归零。
