.PHONY: up down export-contract dev-backend dev-admin check

up: ## 启动本地开发环境（MySQL 8.4）
	docker compose -f infra/compose.yml up -d

down: ## 停止本地开发环境
	docker compose -f infra/compose.yml down

export-contract: ## 重新导出 OpenAPI 锁定工件
	cd Service && uv run python scripts/export_openapi.py

dev-backend: ## 起后端 http://127.0.0.1:8100
	cd Service && uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100

dev-admin: ## 起管理端 http://127.0.0.1:5173
	pnpm --filter @wa/admin dev

check: ## 本地全绿判定集（对齐 CI）
	cd Service && uv run pytest && uv run ruff check app tests scripts && uv run mypy app
	pnpm -r run lint
	pnpm -r run typecheck
	pnpm -r test
	pnpm -r build
