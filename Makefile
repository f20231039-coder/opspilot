# OpsPilot commands. Targets marked "planned" exist in the plan but are not built yet.
PY = uv run python -m opspilot.cli

.PHONY: help setup test lint smoke fetch ingest stats seed-db serve mcp-knowledge mcp-data eval-knowledge eval-agents redteam

help:
	@echo "ready:   setup test lint smoke fetch ingest stats   (TENANT=tenant_a|tenant_b, STEPS=...)"
	@echo "planned: serve mcp-knowledge mcp-data eval-agents redteam"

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

serve mcp-knowledge mcp-data eval-agents redteam:
	@echo "make $@: no make target; see README \"Run it\""; exit 1
