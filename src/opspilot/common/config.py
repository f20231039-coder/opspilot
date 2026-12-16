"""Project settings: defaults < configs/settings.yaml < OPSPILOT_* environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

SETTINGS_FILE = Path("configs/settings.yaml")


class CrawlerSettings(BaseModel):
    contact: str | None = None  # goes into the User-Agent; set in .env, never committed
    min_delay_s: float = Field(3.0, ge=2.0)  # DATA.md: >= 2-3 s between requests
    max_retries: int = 3
    timeout_s: float = 30.0


class ModelSettings(BaseModel):
    # Free-only: local Ollama models by default ("provider:model" for LangChain's
    # init_chat_model). A free API tier can be set in configs/settings.yaml instead.
    strong: str = "ollama:qwen3:8b"
    small: str = "ollama:qwen3:4b"
    judge: str = "ollama:llama3.1:8b"  # different family from the answer models


class RetrievalSettings(BaseModel):
    candidates: int = 30
    keep: int = 8
    rewrite_limit: int = 2
    regenerate_limit: int = 2


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSPILOT_",
        env_nested_delimiter="__",
        env_file=".env",
        extra="ignore",
    )

    data_dir: Path = Path("data")
    qdrant_url: str | None = None  # None -> Qdrant embedded mode at qdrant_path (free, no server)
    qdrant_path: Path = Path("data/qdrant")
    crawler: CrawlerSettings = CrawlerSettings()
    models: ModelSettings = ModelSettings()
    retrieval: RetrievalSettings = RetrievalSettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        yaml_source = YamlConfigSettingsSource(settings_cls, yaml_file=SETTINGS_FILE)
        return (init_settings, env_settings, dotenv_settings, yaml_source)


@lru_cache
def get_settings() -> Settings:
    return Settings()
