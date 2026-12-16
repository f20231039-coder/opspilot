"""Docs pages of one checked-out version -> (Document, ParsedDoc)."""

import hashlib
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from opspilot.common.contracts import DocKind, Document
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.ingest.parse.markdown_parser import parse_markdown

SOURCE = "Pydantic"
ROOT_TOPIC = "overview"


def page_slug(rel: str) -> str:
    """'concepts/json_schema.md' -> 'concepts_json_schema' (stable doc id part)."""
    stem = rel.removesuffix(".md").lower()
    return re.sub(r"[^a-z0-9_.-]+", "_", stem.replace("/", "_")).strip("_")


def fallback_title(rel: str) -> str:
    """'concepts/json_schema.md' -> 'Json schema' (for pages whose title lives only in mkdocs nav)."""
    return rel.removesuffix(".md").rsplit("/", 1)[-1].replace("_", " ").replace("-", " ").capitalize()


def doc_id_for(label: str, rel: str) -> str:
    return f"pyd_{label}_{page_slug(rel)}"


def version_documents(checkout: Path, *, tenant: str, label: str, tag: str, web_url: str, docs_dir: str,
                      migration_page: str, committed_at: datetime, fetched_at: datetime | None,
                      failures: list[dict]) -> Iterator[tuple[Document, ParsedDoc]]:
    docs_root = checkout / docs_dir
    for path in sorted(docs_root.rglob("*.md")):
        rel = path.relative_to(docs_root).as_posix()
        if any(part.startswith(".") for part in rel.split("/")):
            continue  # ".benchmarks_table.md" etc. are snippets included into pages, not pages
        data = path.read_bytes()
        parsed = parse_markdown(data.decode("utf-8", errors="replace"), title_hint=fallback_title(rel))
        url = f"{web_url.rstrip('/')}/blob/{tag}/{docs_dir}/{rel}"
        if not parsed.ok:
            failures.append({"url": url, "title": f"{label}/{rel}", "reason": parsed.failure_reason})
            continue
        top = rel.split("/", 1)[0] if "/" in rel else ROOT_TOPIC
        yield Document(
            doc_id=doc_id_for(label, rel), tenant=tenant, source=SOURCE,
            kind=DocKind.migration_guide if rel == migration_page else DocKind.doc_page,
            title=parsed.title or fallback_title(rel), version=label, issue_date=committed_at.date(), refs=[],
            language=parsed.language, source_url=url, fetched_at=fetched_at,
            sha256=hashlib.sha256(data).hexdigest(), provenance="official", topics=[top],
            attrs={"path": rel, "tag": tag},
        ), parsed
