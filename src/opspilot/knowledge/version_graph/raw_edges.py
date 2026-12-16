"""Edges as extracted, before their targets are resolved to doc_ids."""

from datetime import date

from pydantic import BaseModel, model_validator

from opspilot.common.contracts import EdgeMethod, EdgeType


class RawEdge(BaseModel):
    tenant: str
    source_doc: str
    type: EdgeType
    target_doc: str | None = None        # already-resolved target (e.g. version chains)
    target_ref: str | None = None
    target_key: str | None = None  # adapter-specific locator, e.g. "page:11566"
    target_title: str | None = None
    target_para: str | None = None
    effective_date: date | None
    effective_version: str | None = None  # e.g. "2.0" when a change is tied to a release
    observed_date: date | None = None  # when we saw it, for lists without a per-row date
    evidence_text: str
    method: EdgeMethod
    confidence: float

    @model_validator(mode="after")
    def _check(self) -> "RawEdge":
        if not (self.target_doc or self.target_ref or self.target_key or self.target_title):
            raise ValueError("an edge needs at least one way to identify its target")
        if self.method is EdgeMethod.official_list and self.confidence != 1.0:
            raise ValueError("official_list edges are ground truth (confidence 1.0)")
        return self
