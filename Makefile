all:
	@echo "targets: setup crawl parse stats test lint"

setup:
	uv sync

crawl parse stats:
	uv run python -m opspilot.cli $@

test:
	uv run pytest

lint:
	uv run ruff check src tests

.PHONY: all setup crawl parse stats test lint
