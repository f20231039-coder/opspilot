"""Docs pages of one checked-out version -> (Document, ParsedDoc)."""

import hashlib
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from opspilot.common.contracts import DocKind, Document
from opspilot.ingest.adapters.pydantic_docs.api_reference import expand_page
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.ingest.parse.markdown_parser import parse_markdown

SOURCE = "Pydantic"
_INCLUDE = re.compile(r"\{!\s*([^!]+?)\s*!\}")  # markdown-include (v1 docs): {!path!}, base path docs/
ROOT_TOPIC = "overview"


def page_slug(rel: str) -> str:
    """'concepts/json_schema.md' -> 'concepts_json_schema' (stable doc id part)."""
    stem = rel.removesuffix(".md").lower()
    return re.sub(r"[^a-z0-9_.-]+", "_", stem.replace("/", "_")).strip("_")


def fallback_title(rel: str) -> str:
    """'concepts/json_schema.md' -> 'Json schema' (for pages whose title lives only in mkdocs nav)."""
    return rel.removesuffix(".md").rsplit("/", 1)[-1].replace("_", " ").replace("-", " ").capitalize()


def inline_includes(text: str, docs_root: Path) -> str:
    """Resolve v1's markdown-include markers the way its docs build did.

    `{!.tmp_examples/NAME.md!}` was generated from `examples/NAME.py`: inline that source as a
    Python block. Other includes are inlined from the docs folder. Generated files we do not have
    (the changelog, covered by the release-note documents) are dropped rather than left as markers.
    """
    def resolve(m: re.Match) -> str:
        target = m.group(1)
        if target.startswith(".tmp_examples/"):
            source = docs_root / "examples" / (Path(target).stem + ".py")
            if source.exists():
                return "```py\n" + source.read_text(encoding="utf-8").rstrip("\n") + "\n```"
            return ""
        path = docs_root / target
        return path.read_text(encoding="utf-8").strip() if path.is_file() else ""

    return _INCLUDE.sub(resolve, text)


def doc_id_for(label: str, rel: str) -> str:
    return f"pyd_{label}_{page_slug(rel)}"


def version_documents(checkout: Path, *, tenant: str, label: str, tag: str, web_url: str, docs_dir: str,
                      migration_page: str, committed_at: datetime, fetched_at: datetime | None,
                      failures: list[dict], renderer=None) -> Iterator[tuple[Document, ParsedDoc]]:
    docs_root = checkout / docs_dir
    for path in sorted(docs_root.rglob("*.md")):
        rel = path.relative_to(docs_root).as_posix()
        if any(part.startswith(".") for part in rel.split("/")):
            continue  # ".benchmarks_table.md" etc. are snippets included into pages, not pages
        data = path.read_bytes()
        text = inline_includes(data.decode("utf-8", errors="replace"), docs_root)
        url = f"{web_url.rstrip('/')}/blob/{tag}/{docs_dir}/{rel}"
        if renderer is not None:
            expanded = expand_page(text, renderer)
            if expanded is None:
                failures.append({"url": url, "title": f"{label}/{rel}",
                                 "reason": "API reference stub could not be rendered from source"})
                continue
            text = expanded
        parsed = parse_markdown(text, title_hint=fallback_title(rel))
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
