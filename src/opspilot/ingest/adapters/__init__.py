"""Source adapter registry: the one place that knows which adapters exist.

Core code reaches adapters only through this mapping (enforced by tests/test_architecture.py).
Factories import lazily so that loading the registry does not load every adapter.
"""

from collections.abc import Callable

from opspilot.common.config import Settings
from opspilot.ingest.adapter import SourceAdapter
from opspilot.ingest.sources import load_sources
from opspilot.tenancy.context import TenantConfig

AdapterFactory = Callable[[TenantConfig, Settings], SourceAdapter]


def _rbi_slice(cfg: TenantConfig, settings: Settings) -> SourceAdapter:
    from opspilot.ingest.adapters.rbi_slice.adapter import RbiAdapter

    return RbiAdapter(cfg.name, load_sources()["rbi"])


def _pydantic_docs(cfg: TenantConfig, settings: Settings) -> SourceAdapter:
    from opspilot.ingest.adapters.pydantic_docs.adapter import PydanticDocsAdapter

    return PydanticDocsAdapter(cfg.name, load_sources()["pydantic_docs"])


ADAPTERS: dict[str, AdapterFactory] = {
    "rbi_slice": _rbi_slice,
    "pydantic_docs": _pydantic_docs,
}
