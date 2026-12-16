"""How RBI documents are named and found in the version graph."""

import hashlib
import re

from opspilot.common.contracts import DocKind, Document
from opspilot.ingest.adapters.rbi_slice.ids import dept_doc_id, rbi_doc_id
from opspilot.ingest.adapters.rbi_slice.official_lists import page_id
from opspilot.knowledge.version_graph.raw_edges import RawEdge

SOURCE = "RBI"
PAGE_KEY = "page:"


def page_key(pid: int) -> str:
    return f"{PAGE_KEY}{pid}"


class RbiNaming:
    def keys(self, doc: Document) -> list[str]:
        pid = page_id(doc.source_url)
        return [page_key(pid)] if pid is not None else []

    def title_key(self, title: str) -> str:
        title = re.sub(r"\(\s*updated as on[^)]*\)", "", title, flags=re.IGNORECASE)
        return re.sub(r"[^a-z0-9]+", "", title.lower())

    def stub_id(self, raw: RawEdge) -> str:
        if raw.target_ref:
            try:
                return rbi_doc_id(raw.target_ref)
            except ValueError:
                return dept_doc_id(raw.target_ref)
        if raw.target_key and raw.target_key.startswith(PAGE_KEY):
            return f"rbi_page_{raw.target_key.removeprefix(PAGE_KEY)}"
        if raw.target_doc:
            return raw.target_doc
        digest = hashlib.sha1((raw.target_title or "").encode("utf-8")).hexdigest()[:12]
        return f"rbi_title_{digest}"

    def stub(self, doc_id: str, raw: RawEdge, source: Document | None) -> Document:
        is_target = doc_id != raw.source_doc
        ref = raw.target_ref if is_target else None
        title = raw.target_title if is_target else None
        pid = None
        if is_target and raw.target_key and raw.target_key.startswith(PAGE_KEY):
            pid = raw.target_key.removeprefix(PAGE_KEY)
        url = f"https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id={pid}&Mode=0" if pid else ""
        notice_list = "withdrawn_list" in doc_id
        return Document(
            doc_id=doc_id, tenant=raw.tenant, source=SOURCE,
            kind=DocKind.notice_list if notice_list else DocKind.circular,
            version=None, refs=[ref] if ref else [], issue_date=None,
            title=title or ref or doc_id, language="en", source_url=url, fetched_at=None,
            sha256=None, provenance="metadata_only", topics=[], content_bearing=not notice_list,
        )
