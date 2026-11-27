.PHONY: up down t03-up t03-down acceptance-up acceptance-down acceptance-status acceptance-health acceptance-browser-up acceptance-browser-down export-contract check-contract-coverage dev-backend dev-admin docs-check check check-env check-fast check-media-picker check-db ci-status worker-status

# check-db 里的全量 pytest 必须经并发闸门执行：本机只有一份 pytest 槽位，
# 不经过 wa-test 的那次全量在并发锁看来不存在，会与别人的 gated 跑并行（06:15 那两个 pytest 的条件）。
# `?=` 的覆盖只供单测使用；生产口径仍是下面这个绝对路径，放行闸会检查它存在且可执行。
export WA_TEST ?= /home/biaogeai002/.local/bin/wa-test

# 覆盖率报告必须每次唯一：固定路径会读到上一次（甚至几天前）的产物，
# pytest 这次什么都没产出也照样 RC=0 ——「通过」未必是本次结果
# （2026-11-28 实测：11-25 15:45 的 Service/coverage.json 直接放行）。
# 写与校验必须用同一个 $(COV_REPORT)：pytest 写它、test -f 查它、check_coverage.py 读它。
COV_TOKEN := $(shell date +%s%N)
COV_REPORT := coverage.$(COV_TOKEN).json

up: ## 启动本地开发环境（MySQL 8.4）
	docker compose -f infra/compose.yml up -d

down: ## 停止本地开发环境
	docker compose -f infra/compose.yml down

t03-up: ## 启动 API05 后端和常驻 connection worker
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 up -d

t03-down: ## 停止 API05 测试后端和 worker
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 down

acceptance-up: ## 启动复用的 Chrome/Evolution/SMTP/ClamAV/API 验收环境
	test -f infra/evolution-smoke/.env.local
	test -f infra/t03/.env.local
	docker compose -f infra/compose.yml up -d
	docker compose -f infra/evolution-smoke/compose.yml --project-directory infra/evolution-smoke up -d
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 up -d
	python3 scripts/acceptance_browser.py start
	for i in $$(seq 1 90); do $(MAKE) acceptance-health >/dev/null 2>&1 && exit 0; sleep 2; done; $(MAKE) acceptance-health

acceptance-down: ## 停止验收容器和浏览器；保留持久卷
	python3 scripts/acceptance_browser.py stop
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 down
	docker compose -f infra/evolution-smoke/compose.yml --project-directory infra/evolution-smoke down
	docker compose -f infra/compose.yml down

acceptance-browser-up: ## 启动固定 19226 CDP 端口的无头 Chrome
	python3 scripts/acceptance_browser.py start

acceptance-browser-down: ## 停止固定验收浏览器
	python3 scripts/acceptance_browser.py stop

acceptance-status: ## 查看验收容器和浏览器状态
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 ps
	docker compose -f infra/evolution-smoke/compose.yml --project-directory infra/evolution-smoke ps
	docker compose -f infra/compose.yml ps
	python3 scripts/acceptance_browser.py status

acceptance-health: ## 检查固定验收环境的外部依赖
	docker compose -f infra/compose.yml exec -T mysql mysqladmin ping -h 127.0.0.1 -proot
	curl --noproxy '*' -fsS http://127.0.0.1:8100/health >/dev/null
	set -a; . infra/evolution-smoke/.env.local; set +a; curl --noproxy '*' -fsS -H "apikey: $$AUTHENTICATION_API_KEY" http://127.0.0.1:8201/ >/dev/null
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 exec -T clamav clamdcheck.sh
	python3 -c 'import smtplib; client=smtplib.SMTP("127.0.0.1", 1025, timeout=5); client.noop(); client.quit()'
	python3 scripts/acceptance_browser.py status

export-contract: ## 重新导出 OpenAPI 锁定工件
	cd Service && uv run python scripts/export_openapi.py

dev-backend: ## 起后端 http://127.0.0.1:8100
	cd Service && uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100

dev-admin: ## 起管理端 http://127.0.0.1:5173
	pnpm --filter @wa/admin dev

docs-check: ## 全量读取文档并检查方向门禁、链接、JSON 与追踪矩阵
	python3 scripts/check_documentation_consistency.py

check: ## 本地全绿判定集（对齐 CI）
	@bash scripts/check_toolchain.sh
	$(MAKE) check-tests-gate
	$(MAKE) docs-check
	$(MAKE) check-contract-coverage
	$(MAKE) check-db
	pnpm -r run lint
	pnpm -r run typecheck
	TMPDIR=/var/tmp WA_TEST_TYPE=vitest $(WA_TEST) pnpm -r test
	pnpm -r build

check-tests-gate: ## 测试结构门禁（同名 test 文件等），最前面跑、fail-fast
	bash scripts/gate_tests.sh

check-contract-coverage: ## 校验手写 OpenAPI 覆盖所有已实现 operation 与 schema 闭包
	python3 scripts/check_openapi_coverage.py

check-env: ## 校验 uv/pnpm 在 PATH；缺工具报 ENV: 并 exit 2（0 通过 / 2 无法运行）
	bash scripts/check_toolchain.sh

check-fast: ## 切片快速门禁：工具测试、无库后端单测和前端静态/单测
	@bash scripts/check_toolchain.sh
	$(MAKE) check-contract-coverage
	python3 -m unittest discover -s scripts/tests -p 'test_*.py'
	cd Service && uv run pytest -q --no-cov tests/unit
	cd Service && uv run ruff check app tests scripts
	cd Service && uv run mypy app
	pnpm -r run lint
	pnpm -r run typecheck
	TMPDIR=/var/tmp WA_TEST_TYPE=vitest $(WA_TEST) pnpm -r test

check-media-picker: ## 真实浏览器跑 D11 媒体选择器验收（stub 后端、不建库；不进 check-fast/CI，需本机 Chrome）
	pnpm --filter @wa/admin test:browser:media-picker

ci-status: ## 查询 GitHub Actions 最新 CI 结果（私有仓库需 GITHUB_TOKEN 或 gh auth login）
	python3 scripts/ci_status.py

worker-status: ## 逐个 worker 跑 --status（未接入的打印「未接入」不计失败；任一降级/失败即非 0）
	python3 scripts/worker_status.py

check-db: ## 必须使用以 _test 结尾的专用 MySQL schema（本机默认拒绝，需 ALLOW_FULL_DB=1 显式放行）
	@bash scripts/check_toolchain.sh
	@bash scripts/require_full_db_approval.sh
	cd Service && test -n "$$DATABASE_URL" && uv run python -c 'import os; from sqlalchemy.engine import make_url; schema = make_url(os.environ["DATABASE_URL"]).database or ""; assert schema.endswith("_test"), "DATABASE_URL must target an isolated _test schema"' && uv run alembic upgrade head && uv run alembic downgrade 91fc1cc2c8c1 && uv run alembic upgrade head && REQUIRE_MYSQL_TESTS=1 TMPDIR=/var/tmp $(WA_TEST) uv run pytest -q --cov-report=json:$(COV_REPORT) && { test -f "$(COV_REPORT)" || { echo "COVERAGE: 本次报告不存在：$(COV_REPORT)（不退回旧文件）" >&2; exit 1; }; } && uv run python scripts/check_coverage.py "$(COV_REPORT)" && uv run ruff check app tests scripts && uv run mypy app
