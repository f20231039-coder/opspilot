"""Document metadata from parsed pages: references, dates, department, addressees, type."""

import re
from collections import defaultdict
from datetime import UTC, date, datetime

from opspilot.common.contracts import DocKind, Document
from opspilot.common.ids import dept_doc_id, npci_doc_id, rbi_doc_id
from opspilot.ingest.adapters.rbi_slice.ref_number import (
    RefNumber,
    extract_ref_numbers,
    parse_npci_oc,
)
from opspilot.ingest.listing import Listing
from opspilot.ingest.manifest import FetchRecord
from opspilot.ingest.parse.blocks import ParsedDoc

_DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%d.%m.%Y", "%d-%m-%Y")
_DATE_RE = re.compile(
    r"\b(?:[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]{2,8} \d{4}|\d{2}\.\d{2}\.\d{4}"
    r"|\d{2}-\d{2}-\d{4})\b"
)
_UPDATED_RE = re.compile(r"Updated as on ([A-Z][a-z]+\.? \d{1,2}, \d{4}|\d{2}-\d{2}-\d{4})")
_SALUTATION = re.compile(r"^(Madam|Dear Sir|Sir)\b")
HEADER_BLOCKS = 6
SOURCE = "RBI"
TENANT = "tenant_b"  # wired from tenants.yaml when the adapter is built (Phase F, F7)


def parse_date(text: str) -> date | None:
    for m in _DATE_RE.finditer(text):
        raw = m.group(0).replace(".", "") if not re.fullmatch(r"[\d.\-]+", m.group(0)) else m.group(0)
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
    return None


def classify(title: str) -> DocKind:
    t = title.lower()
    if "frequently asked" in t or re.search(r"\bfaqs?\b", t):
        return DocKind.faq
    if "withdrawal of circulars" in t or "circulars withdrawn" in t:
        return DocKind.notice_list
    if t.startswith("amendment") or "amendment to" in t or "amendments to" in t:
        return DocKind.amendment
    if "master direction" in t:
        return DocKind.regulation
    return DocKind.circular


def _attrs(department: str | None, addressees: list[str]) -> dict[str, str]:
    attrs = {}
    if department:
        attrs["department"] = department
    if addressees:
        attrs["addressees"] = "; ".join(addressees)
    return attrs


def _doc_id(refs: list[RefNumber], sha: str) -> str:
    for kind, build in (("rbi_serial", rbi_doc_id), ("dept_ref", dept_doc_id)):
        ref = next((r for r in refs if r.kind == kind), None)
        if ref:
            return build(ref.normalized)
    npci = next((r for r in refs if r.kind == "npci_oc"), None)
    if npci:
        return npci_doc_id(*parse_npci_oc(npci.normalized))
    return f"unref_{sha[:12]}"


def _department(refs: list[RefNumber]) -> str | None:
    dept = next((r for r in refs if r.kind == "dept_ref"), None)
    if dept:
        tokens = [t for t in dept.normalized.split(".") if t and t != "CO"]
        return tokens[0] if tokens else None
    serial = next((r for r in refs if r.kind == "rbi_serial"), None)
    m = re.match(r"RBI/([A-Z]{2,})/", serial.normalized) if serial else None
    return m.group(1) if m else None


def extract_metadata(parsed: ParsedDoc, rec: FetchRecord, topics: list[str]) -> Document:
    head = parsed.blocks[:HEADER_BLOCKS]
    head_text = "\n".join(b.text for b in head)
    refs = extract_ref_numbers(head_text) or extract_ref_numbers(rec.title)

    addressees: list[str] = []
    for b in head:
        if _SALUTATION.match(b.text):
            break
        if b.text.startswith("All "):
            addressees += [a.strip() for a in b.text.split(" / ") if a.strip()]

    subject = next((b.text for b in parsed.blocks if b.kind == "heading"), rec.title) or rec.title
    languages = {b.language for b in parsed.blocks}
    language = "mixed" if "mixed" in languages or {"en", "hi"} <= languages else (
        "hi" if languages == {"hi"} else "en")

    version_date = None
    for text in (rec.version_label or "", subject, rec.title):
        if m := _UPDATED_RE.search(text):
            version_date = parse_date(m.group(1))
            break

    kind = classify(rec.title or subject)
    return Document(
        doc_id=_doc_id(refs, rec.sha256),
        tenant=rec.tenant,
        source=SOURCE,
        kind=kind,
        title=subject,
        version=version_date.isoformat() if version_date else None,
        refs=[r.normalized for r in refs],
        issue_date=parse_date(head_text),
        language=language,
        source_url=rec.url,
        fetched_at=rec.fetched_at,
        sha256=rec.sha256,
        provenance="official",
        topics=topics,
        content_bearing=kind is not DocKind.notice_list,
        attrs=_attrs(_department(refs), addressees),
    )


def metadata_only(listing: Listing) -> Document:
    """Metadata node for a document whose text is not public (never invent its contents)."""
    refs = extract_ref_numbers(listing.ref_hint or "") or extract_ref_numbers(listing.title)
    kind = classify(listing.title)
    return Document(
        doc_id=_doc_id(refs, re.sub(r"\W", "", listing.title.lower())[:12].ljust(12, "0")),
        tenant=TENANT,
        source=SOURCE,
        kind=kind,
        title=listing.title,
        version=None,
        refs=[r.normalized for r in refs],
        issue_date=listing.listed_date,
        content_bearing=kind is not DocKind.notice_list,
        language="en",
        source_url=listing.url or listing.source_page,
        fetched_at=None,
        sha256=None,
        provenance="metadata_only",
        topics=[],
    )


def version_date_of(meta: Document) -> date:
    if meta.version:
        return date.fromisoformat(meta.version)
    m = _UPDATED_RE.search(meta.title)
    if m and (d := parse_date(m.group(1))):
        return d
    if meta.fetched_at:
        return meta.fetched_at.date()
    return meta.issue_date or date.min


def dedupe(metas: list[Document]) -> list[Document]:
    """One entry per document version; older versions get @<version date> ids.

    Copies of the same version (same version date, different bytes, e.g. a live page fetched
    earlier and RBI's archive page fetched later) collapse to the most recently fetched copy,
    so every resulting doc_id is unique.
    """
    groups: dict[str, list[Document]] = defaultdict(list)
    for meta in metas:
        group = groups[meta.doc_id]
        if not any(m.sha256 == meta.sha256 for m in group):
            group.append(meta)
    result: list[Document] = []
    for doc_id, group in groups.items():
        by_version: dict[date, Document] = {}
        for m in group:
            key = version_date_of(m)
            kept = by_version.get(key)
            if kept is None or _fetched(m) > _fetched(kept):
                by_version[key] = m
        *older, newest = [by_version[k] for k in sorted(by_version)]
        result += [m.model_copy(update={"doc_id": f"{doc_id}@{version_date_of(m).isoformat()}"})
                   for m in older]
        result.append(newest)
    return result


def _fetched(meta: Document) -> datetime:
    return meta.fetched_at or datetime.min.replace(tzinfo=UTC)
