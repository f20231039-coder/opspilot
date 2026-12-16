import pytest
from pydantic import ValidationError

from opspilot.common.config import CrawlerSettings, Settings


def test_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no configs/settings.yaml here -> pure defaults
    s = Settings()
    assert s.crawler.min_delay_s == 3.0
    assert s.retrieval.candidates == 30 and s.retrieval.rewrite_limit == 2


def test_defaults_are_free(tmp_path, monkeypatch):
    # Free-only rule: local Ollama models and Qdrant embedded mode by default.
    monkeypatch.chdir(tmp_path)
    s = Settings()
    assert s.models.strong.startswith("ollama:")
    assert s.models.small.startswith("ollama:")
    assert s.models.judge.startswith("ollama:")
    assert s.models.judge.split(":")[1] != s.models.strong.split(":")[1]  # judge from another family
    assert s.qdrant_url is None  # no server needed
    assert s.qdrant_path == tmp_path.joinpath("data", "qdrant").relative_to(tmp_path)


def test_yaml_file_is_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "settings.yaml").write_text("retrieval:\n  keep: 6\n")
    assert Settings().retrieval.keep == 6


def test_env_override(monkeypatch):
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "crawler@example.org")
    assert Settings().crawler.contact == "crawler@example.org"


def test_min_delay_floor():
    with pytest.raises(ValidationError):
        CrawlerSettings(min_delay_s=1.0)  # spec floor: >= 2 s between requests
