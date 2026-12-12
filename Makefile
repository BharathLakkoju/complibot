.PHONY: bootstrap up down api worker web crawler schemas migrate packs-validate test lint eval-smoke

bootstrap:
	uv sync --all-extras
	cd apps/web && pnpm install
	uv run pre-commit install 2>/dev/null || true

crawler:
	cd apps/crawler && go run ./cmd/crawler

up:
	docker compose up -d
	uv run python scripts/init_localstack.py

down:
	docker compose down

migrate:
	uv run alembic -c apps/api/alembic.ini upgrade head

export PYTHONPATH := packages/complibot/src;.

api:
	uv run uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	uv run python apps/worker/main.py

web:
	pnpm -C apps/web dev

schemas:
	uv run python scripts/codegen_schemas.py

packs-validate:
	uv run python scripts/packs_validate.py

test:
	uv run pytest -q

lint:
	uv run ruff check packages tests scripts
	uv run ruff format --check packages tests scripts

eval-smoke:
	uv run python eval/run_eval.py --gold v0 --subset smoke --fail-on-gate

demo-proof-local:
	uv run python scripts/demo_proof.py --api-url http://127.0.0.1:8000 --base-url http://127.0.0.1:8000 --label local --ensure-local-api
