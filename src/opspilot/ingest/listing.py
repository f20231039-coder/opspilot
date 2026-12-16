"""Items found on a listing page, and the summary a crawler returns."""

from dataclasses import dataclass, field
from datetime import date

from opspilot.common.models import Issuer


@dataclass(frozen=True)
class Listing:
    url: str | None  # None for non-public NPCI circulars
    title: str
    issuer: Issuer
    listed_date: date | None
    source_page: str
    ref_hint: str | None = None
    public: bool = True


@dataclass
class CrawlReport:
    fetched: int = 0
    skipped: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # (url, reason)
    metadata_only: list[Listing] = field(default_factory=list)
