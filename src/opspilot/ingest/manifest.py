"""Versioned crawl manifest (data/manifest.parquet): one row per distinct (url, sha256)."""

from datetime import datetime
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel

from opspilot.common.models import Issuer


class FetchRecord(BaseModel):
    url: str
    final_url: str
    fetched_at: datetime
    sha256: str
    content_type: str
    local_path: str
    issuer: Issuer
    source_page: str
    provenance: Literal["official", "wayback"]
    http_status: int
    title: str
    version_label: str | None = None  # e.g. 'Updated as on Sep 15, 2025' for archived versions


_SCHEMA = {
    name: (pl.Datetime("us", "UTC") if name == "fetched_at"
           else pl.Int64 if name == "http_status" else pl.Utf8)
    for name in FetchRecord.model_fields
}


class Manifest:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._records: list[FetchRecord] = []
        if self.path.exists():
            df = pl.read_parquet(self.path)
            self._records = [FetchRecord(**row) for row in df.iter_rows(named=True)]

    def add(self, rec: FetchRecord) -> bool:
        """Add a fetch; False if this exact content (url + sha256) is already recorded."""
        if any(r.url == rec.url and r.sha256 == rec.sha256 for r in self._records):
            return False
        self._records.append(rec)
        return True

    def versions(self, url: str) -> list[FetchRecord]:
        return sorted((r for r in self._records if r.url == url), key=lambda r: r.fetched_at)

    def latest(self, url: str) -> FetchRecord | None:
        versions = self.versions(url)
        return versions[-1] if versions else None

    def records(self) -> list[FetchRecord]:
        return list(self._records)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rows = [r.model_dump(mode="python") for r in self._records]
        pl.DataFrame(rows, schema=_SCHEMA).write_parquet(self.path)
