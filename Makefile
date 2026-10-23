.PHONY: up down t03-up t03-down export-contract dev-backend dev-admin check check-db ci-status

up: ## 启动本地开发环境（MySQL 8.4）
	docker compose -f infra/compose.yml up -d

down: ## 停止本地开发环境
	docker compose -f infra/compose.yml down

t03-up: ## 启动 API05 后端和常驻 connection worker
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 up -d

t03-down: ## 停止 API05 测试后端和 worker
	docker compose -f infra/t03/compose.yml --project-directory infra/t03 down

export-contract: ## 重新导出 OpenAPI 锁定工件
	cd Service && uv run python scripts/export_openapi.py

dev-backend: ## 起后端 http://127.0.0.1:8100
	cd Service && uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100

dev-admin: ## 起管理端 http://127.0.0.1:5173
	pnpm --filter @wa/admin dev

check: ## 本地全绿判定集（对齐 CI）
	$(MAKE) check-db
	pnpm -r run lint
	pnpm -r run typecheck
	pnpm -r test
	pnpm -r build

ci-status: ## 查询 GitHub Actions 最新 CI 结果（私有仓库需 GITHUB_TOKEN 或 gh auth login）
	python3 scripts/ci_status.py

check-db: ## 必须使用以 _test 结尾的专用 MySQL schema
	cd Service && test -n "$$DATABASE_URL" && uv run python -c 'import os; from sqlalchemy.engine import make_url; schema = make_url(os.environ["DATABASE_URL"]).database or ""; assert schema.endswith("_test"), "DATABASE_URL must target an isolated _test schema"' && uv run alembic upgrade head && uv run alembic downgrade 91fc1cc2c8c1 && uv run alembic upgrade head && REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json && uv run python scripts/check_coverage.py coverage.json && uv run ruff check app tests scripts && uv run mypy app
