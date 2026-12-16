# OpsPilot commands. Targets marked "planned" exist in the plan but are not built yet.
PY = uv run python -m opspilot.cli

.PHONY: help setup test lint smoke crawl parse stats ingest seed-db serve mcp-knowledge mcp-data eval-knowledge eval-agents redteam

help:
	@echo "ready:   setup test lint smoke crawl parse stats"
	@echo "planned: ingest seed-db serve mcp-knowledge mcp-data eval-knowledge eval-agents redteam"

setup:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check src tests

smoke:  ## live check of the configured LLMs (needs .env keys)
	uv run python scripts/llm_smoke.py

crawl parse stats:
	$(PY) $@

ingest seed-db serve mcp-knowledge mcp-data eval-knowledge eval-agents redteam:
	@echo "make $@: not implemented yet (see TASKS.md)"; exit 1
