# OpsPilot commands. `make help` lists them.
PY = uv run python -m opspilot.cli

.PHONY: help setup test lint smoke fetch ingest stats seed-db serve web record mcp-server mcp-knowledge mcp-data eval-knowledge eval-agents redteam

help:
	@echo "setup test lint smoke                     install, offline tests, lint, live model check"
	@echo "fetch stats ingest seed-db                build the data (TENANT=tenant_a|tenant_b, STEPS=...)"
	@echo "serve web record                          API on :8000, site on :3000, re-record the site's runs"
	@echo "mcp-server mcp-knowledge mcp-data         MCP servers (USER=..., TENANT=...)"
	@echo "eval-knowledge eval-agents redteam        evaluations"

setup:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check src tests

smoke:  ## live check of the configured LLMs (needs .env keys)
	uv run python scripts/llm_smoke.py

TENANT ?= tenant_b
STEPS ?= fetch,parse,graph,chunk

fetch stats:
	$(PY) $@ --tenant $(TENANT)

ingest:
	$(PY) ingest --tenant $(TENANT) --steps $(STEPS)

eval-knowledge:  ## resumable: re-run after a quota stop to continue
	uv run python -m opspilot.eval.run_knowledge_eval

seed-db:  ## company databases: Olist (download by hand into data/tenant_a/raw/olist/) + synthetic tables
	uv run python scripts/seed_db.py

serve:
	uv run uvicorn opspilot.api.app:create_app --factory --port 8000

web:
	cd web && corepack pnpm install && corepack pnpm dev

record:
	uv run python -m opspilot.demo.record --out web/public/runs

USER ?= orbit-operator
mcp-server:
	uv run python -m opspilot.mcp_servers.opspilot_server --user $(USER)

mcp-knowledge:
	uv run python -m opspilot.mcp_servers.knowledge_server --tenant $(TENANT)

mcp-data:
	uv run python -m opspilot.mcp_servers.company_data_server --tenant $(TENANT)

eval-agents:
	uv run python -m opspilot.eval.run_agent_eval

redteam:
	uv run python -m opspilot.eval.redteam_runner
