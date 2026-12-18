"""Append-only audit log (JSONL): one event per proposed action, whatever happened to it."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal["executed", "failed", "denied", "rejected", "aborted"]


class AuditEvent(BaseModel):
    ts: str = Field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    tenant: str
    user: str
    run_id: str
    tool: str
    args_hash: str
    decision: str  # approve | edit | reject | none (never reached approval)
    outcome: Outcome
    proposal_id: str
    approver: str | None = None
    detail: str = ""


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def write(self, event: AuditEvent) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(event.model_dump_json() + "\n")

    def read(self, *, tenant: str | None = None) -> list[AuditEvent]:
        """All events, or one tenant's only (what any tenant-facing reader must use)."""
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        events = [AuditEvent.model_validate(json.loads(line)) for line in lines if line.strip()]
        return [e for e in events if tenant is None or e.tenant == tenant]

    def handled(self, proposal_id: str, *, tenant: str | None = None) -> bool:
        """True once any outcome was recorded for this proposal (the idempotency key)."""
        return any(e.proposal_id == proposal_id for e in self.read(tenant=tenant))
