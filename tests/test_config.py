import pytest
from pydantic import ValidationError

from opspilot.common.config import CrawlerSettings, Settings


def test_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no configs/settings.yaml here -> pure defaults
    s = Settings()
    assert s.crawler.min_delay_s == 3.0
    assert s.retrieval.candidates == 30 and s.retrieval.rewrite_limit == 2


def test_defaults_use_gemini_primary_and_no_paid_default(tmp_path, monkeypatch):
    # Free-first: Gemini free tier for small/strong; Bedrock (paid) only when configured.
    monkeypatch.chdir(tmp_path)
    s = Settings()
    assert s.models.small.startswith("google_genai:")
    assert s.models.strong.startswith("google_genai:")
    assert s.models.fallback is None
    assert s.models.judge is None
    assert s.models.max_cost_usd_per_run == 0.05
    assert s.models.timeout_s == 120 and s.models.max_retries == 2  # Gemini free tier is slow at peak
    assert s.qdrant_url is None  # no server needed
    assert s.qdrant_dir == tmp_path.joinpath("data", "qdrant").relative_to(tmp_path)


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


def test_qdrant_folder_follows_the_data_folder_unless_set(tmp_path):
    from opspilot.common.config import Settings

    assert Settings(data_dir=tmp_path).qdrant_dir == tmp_path / "qdrant"
    assert Settings(data_dir=tmp_path, qdrant_path=tmp_path / "elsewhere").qdrant_dir == tmp_path / "elsewhere"


def test_provider_credentials_in_dotenv_reach_the_environment(tmp_path, monkeypatch):
    from opspilot.common.config import PROVIDER_ENV, export_provider_env

    monkeypatch.chdir(tmp_path)
    for name in ("GOOGLE_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "AWS_REGION", "UNRELATED_SECRET"):
        monkeypatch.setenv(name, "x")  # registers the name, so monkeypatch removes whatever the test exports
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_REGION", "already-set")
    (tmp_path / ".env").write_text("GOOGLE_API_KEY=g-test\nAWS_BEARER_TOKEN_BEDROCK=b-test\nAWS_REGION=ignored\n"
                                   "UNRELATED_SECRET=nope\nOPSPILOT_DATA_DIR=x\n", encoding="utf-8")
    exported = export_provider_env(tmp_path / ".env")
    import os

    assert os.environ["GOOGLE_API_KEY"] == "g-test" and os.environ["AWS_BEARER_TOKEN_BEDROCK"] == "b-test"
    assert os.environ["AWS_REGION"] == "already-set"          # an existing value is never overridden
    assert "UNRELATED_SECRET" not in os.environ                # only provider credentials are exported
    assert set(exported) == {"GOOGLE_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"}  # names only, never values
    assert {"GOOGLE_API_KEY", "AWS_ACCESS_KEY_ID", "AWS_BEARER_TOKEN_BEDROCK", "AWS_REGION"} <= set(PROVIDER_ENV)
    assert export_provider_env(tmp_path / "missing.env") == []


def test_sql_limits_come_from_settings():
    from opspilot.common.config import Settings

    s = Settings()
    assert s.sql.max_rows == 200 and s.sql.timeout_s == 5.0
