"""Project settings: defaults < configs/settings.yaml < OPSPILOT_* environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    min_delay_s: float = Field(3.0, ge=2.0)  # docs/DATA.md: >= 2-3 s between requests
    max_retries: int = 3
    timeout_s: float = 30.0


class ModelSettings(BaseModel):
    """LLM roles as LangChain `init_chat_model` ids ("provider:model").

    Free-first: Gemini free tier for the small and strong roles; `fallback` (Bedrock,
    paid) is used only when configured; `judge` must be a different model family.
    """

    small: str = "google_genai:gemini-flash-lite-latest"
    strong: str = "google_genai:gemini-flash-latest"
    fallback: str | None = None
    judge: str | None = None
    # asked the same prompt when the answering model declines (free Gemini, or a priced Bedrock model)
    second_opinion: str | None = None
    requests_per_minute: dict[str, int] = {}  # model id -> RPM limit (free-tier quotas)
    max_cost_usd_per_run: float = 0.05
    max_cost_usd_per_eval_run: float = 0.50  # an eval run answers ~300 questions; Bedrock fallback ~ $0.0013 each
    timeout_s: float = 120  # free-tier Gemini can take 40 s+ at peak load
    max_retries: int = 2
    prices: dict[str, tuple[float, float]] = {}  # model id -> (USD per 1M input, per 1M output)
    mantle_region: str | None = None  # bedrock_mantle:* region; None -> AWS_REGION


class RetrievalSettings(BaseModel):
    embedding_model: str = "BAAI/bge-m3"
    # None = no reranking: on the 4-core CPU, gte-multilingual took 219 s per 30 candidates and MiniLM-L6
    # did not beat dense+sparse fusion (gold in top 5: 33/40 fused, 31/40 MiniLM@30, 33/40 MiniLM@20).
    reranker_model: str | None = None
    reranker_max_length: int = 256
    # rescore the top N with BGE-M3 dense+sparse+ColBERT (plan Q3). Off: on the 4-core CPU it adds 17 s p50
    # per question at N=10 (26 s at 15, 52 s at 30; measured 2026-12-18), far over the 1.5 s budget
    multivector_candidates: int | None = None
    chunk_context: bool = False
    quote_verified: bool = False  # keep only citations whose quoted sentence is in the evidence (plan Q2)  # embed model-written chunk contexts (plan Q5); needs the contextualize job
    partial_answers: bool = True  # three-way coverage (full / partial / none) instead of a yes/no decline; adopted 2026-12-21
    embed_batch_size: int = 8
    candidates: int = 30
    keep: int = 8
    rewrite_limit: int = 2
    regenerate_limit: int = 2


class SqlSettings(BaseModel):
    max_rows: int = 200     # LIMIT enforced on every model-written query
    timeout_s: float = 5.0  # a query is aborted after this long


class ConnectorSettings(BaseModel):
    mode: Literal["mock", "real"] = "mock"  # mock: in-process stand-ins (tests, CI); real: live external servers


class GithubSettings(BaseModel):
    sandbox_repo: str | None = None  # "owner/repo": the only repository write tools may touch
    mcp_url: str = "https://api.githubcopilot.com/mcp/x/issues"  # official remote server, issues toolset


class ApprovalSettings(BaseModel):
    allow_self_approval: bool = False  # demo policy: whoever triggered a run cannot approve its writes


class HostedSettings(BaseModel):
    """A public deployment (e.g. a free Hugging Face Space): live runs are capped so strangers cannot use up quota."""
    enabled: bool = False
    daily_runs: int = Field(30, ge=1)  # across every visitor, per UTC day
    per_client_per_hour: int = Field(3, ge=1)


class AgentSettings(BaseModel):
    max_steps: int = 8  # supervisor decisions per run; then synthesize
    max_visits_per_agent: int = 2  # one try and one retry per specialist; then it is no longer offered
    sql_retries: int = 2  # data agent: rewrites of rejected SQL (strong model)
    synthesis_retries: int = 2  # re-synthesize after a failed grounding/output check, then abstain


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSPILOT_",
        env_nested_delimiter="__",
        env_file=".env",
        extra="ignore",
    )

    data_dir: Path = Path("data")
    qdrant_url: str | None = None  # None -> Qdrant embedded mode at qdrant_dir (free, no server)
    qdrant_path: Path | None = None  # None -> <data_dir>/qdrant, so a different data_dir never touches this index
    models_dir: Path | None = None  # Hugging Face cache for embedding/reranker models; None -> HF default
    crawler: CrawlerSettings = CrawlerSettings()
    models: ModelSettings = ModelSettings()
    retrieval: RetrievalSettings = RetrievalSettings()
    sql: SqlSettings = SqlSettings()
    agents: AgentSettings = AgentSettings()
    approvals: ApprovalSettings = ApprovalSettings()
    connectors: ConnectorSettings = ConnectorSettings()
    github: GithubSettings = GithubSettings()
    hosted: HostedSettings = HostedSettings()

    @property
    def qdrant_dir(self) -> Path:
        return self.qdrant_path if self.qdrant_path is not None else self.data_dir / "qdrant"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.jsonl"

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


# Credentials that provider SDKs read from the process environment (not OPSPILOT_* settings).
PROVIDER_ENV = (
    "GOOGLE_API_KEY", "GEMINI_API_KEY",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION", "AWS_DEFAULT_REGION",
    "AWS_BEARER_TOKEN_BEDROCK",
    "GITHUB_SANDBOX_TOKEN",
    "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "LANGFUSE_BASE_URL",
)


def export_provider_env(env_file: Path = Path(".env")) -> list[str]:
    """Copy provider credentials from .env into os.environ (never overriding a set value).

    pydantic-settings reads .env only for OPSPILOT_* fields; the Gemini and Bedrock SDKs read
    their keys from the environment. Returns the names exported (never the values).
    """
    import os

    from dotenv import dotenv_values

    if not Path(env_file).exists():
        return []
    exported = []
    for name, value in dotenv_values(env_file).items():
        if name in PROVIDER_ENV and value and not os.environ.get(name):
            os.environ[name] = value
            exported.append(name)
    return exported


@lru_cache
def get_settings() -> Settings:
    export_provider_env()
    return Settings()
