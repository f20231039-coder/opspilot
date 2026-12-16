"""configs/sources.yaml: per-adapter source settings (URLs, pinned versions, scope)."""

from pathlib import Path

import yaml

SOURCES_FILE = Path("configs/sources.yaml")


def load_sources(path: Path = SOURCES_FILE) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
