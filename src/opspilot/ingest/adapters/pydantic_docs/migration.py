"""The v2 migration guide -> API changes (renamed / deprecated / removed / behaviour) and edges.

Structure used (docs/migration.md):
  | Pydantic V1 | Pydantic V2 | tables      -> renamed (deprecated under a "Deprecated..." heading)
  "Removed in Pydantic V2" bullet list     -> removed
  headings "`a` has been renamed to `b`"   -> renamed
  headings "`a` and `b` are deprecated"    -> deprecated (replacement from "replaced with `c`")
  headings "`a` is no longer ..."          -> behaviour (no edge: the API still exists)
"""

import re
from collections import defaultdict

from opspilot.common.contracts import DocKind, Document, EdgeMethod, EdgeType
from opspilot.ingest.parse.blocks import Block, ParsedDoc
from opspilot.knowledge.version_graph.changes import ApiChange
from opspilot.knowledge.version_graph.raw_edges import RawEdge

MIGRATION_VERSION = "2.0"
_CODE = re.compile(r"`([^`]+)`")
_SYMBOL = re.compile(r"^@?[A-Za-z_][\w.]*(\(\))?$")
_CALL = re.compile(r"\.([A-Za-z_]\w*)\(")  # ".dict(" in prose or code: a method call
_REPLACED = re.compile(r"`@?([\w.]+)`[^`]*?\bdeprecated\b[^`]*?replaced\s+with\s+\[?`@?([\w.]+)`", re.DOTALL)
EDGE_FOR = {"renamed": EdgeType.renamed_to, "removed": EdgeType.removed_in, "deprecated": EdgeType.deprecated_in}


def symbol(text: str) -> str | None:
    """'`@validator`' / '`dict()`' / '[`x.Y`](#a)' -> 'validator' / 'dict' / 'x.Y'; None if not an API name."""
    m = _CODE.search(text)
    raw = (m.group(1) if m else text).strip().removeprefix(".")  # ".dict()" method notation
    if not _SYMBOL.match(raw):
        return None
    return raw.removeprefix("@").removesuffix("()")


def _symbols(text: str) -> list[str]:
    return [s for s in (symbol(f"`{c}`") for c in _CODE.findall(text)) if s]


def _table_rows(block: Block) -> list[list[str]]:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in block.text.splitlines()]
    return [r for r in rows if r and not set("".join(r)) <= set("-: ")]


def _is_v1_v2_table(rows: list[list[str]]) -> bool:
    header = " ".join(rows[0]).lower() if rows else ""
    return "v1" in header and "v2" in header


def extract_changes(parsed: ParsedDoc, *, doc_id: str, tenant: str,
                    version: str = MIGRATION_VERSION) -> list[ApiChange]:
    found: dict[tuple[str, str], ApiChange] = {}

    def add(old: str | None, new: str | None, change: str, evidence: str) -> None:
        if old and (old, change) not in found:
            found[(old, change)] = ApiChange(tenant=tenant, old_symbol=old, new_symbol=new, change=change,
                                             version=version, evidence=evidence[:400], source_doc=doc_id)

    for block in parsed.blocks:
        section = " ".join(block.section_path).lower()
        heading = block.section_path[-1] if block.section_path else ""
        if block.kind == "table":
            rows = _table_rows(block)
            if _is_v1_v2_table(rows):
                kind = "deprecated" if "deprecated" in heading.lower() else "renamed"
                for row in rows[1:]:
                    if len(row) >= 2:
                        add(symbol(row[0]), symbol(row[1]), kind, "| " + " | ".join(row) + " |")
        elif block.kind == "heading":
            text = block.text
            names = _symbols(text)
            if not names:
                continue
            lowered = text.lower()
            if "renamed to" in lowered and len(names) >= 2:
                add(names[0], names[1], "renamed", text)
            elif "deprecated" in lowered:
                for name in names:
                    add(name, None, "deprecated", text)
            elif "no longer" in lowered:
                add(names[0], None, "behaviour", text)
        elif block.kind == "list" and "removed in" in section:
            names = _symbols(block.text)
            if names and block.text.lstrip("-*+ ").startswith("`"):
                add(names[0], None, "removed", block.text)
        if block.kind in ("list", "text") and "deprecated" in heading.lower():
            for old, new in _REPLACED.findall(block.text):
                key = (old, "deprecated")
                if key in found and found[key].new_symbol is None:
                    found[key] = found[key].model_copy(update={"new_symbol": new})
    return list(found.values())


def method_key(name: str) -> str:
    """The pages_by_symbol key for calls of a method: 'dict' -> 'dict()'."""
    return f"{name}()"


def is_method_change(change: ApiChange) -> bool:
    """Table rows written as calls ("`dict()`") rename methods, not the `dict` type."""
    return f"`{change.old_symbol}()`" in change.evidence or f"`.{change.old_symbol}()`" in change.evidence


def symbol_pages(docs: list[Document], parsed: dict[str, ParsedDoc], *, version: str) -> dict[str, list[str]]:
    """API names in code spans of one version's docs pages -> the pages naming them;
    method calls anywhere on the page (".dict(", code included) under method_key(name)."""
    pages: dict[str, set[str]] = defaultdict(set)
    for doc in docs:
        if doc.version != version or doc.kind is not DocKind.doc_page or doc.doc_id not in parsed:
            continue
        for block in parsed[doc.doc_id].blocks:
            for name in _CALL.findall(block.text):
                pages[method_key(name)].add(doc.doc_id)
            if block.kind == "code":
                continue
            for name in _symbols(block.text):
                pages[name].add(doc.doc_id)
                pages[name.rsplit(".", 1)[-1]].add(doc.doc_id)
    return {name: sorted(ids) for name, ids in pages.items()}


def changes_to_edges(changes: list[ApiChange], pages_by_symbol: dict[str, list[str]]) -> list[RawEdge]:
    edges: dict[tuple[str, str, str], RawEdge] = {}
    for change in changes:
        edge_type = EDGE_FOR.get(change.change)
        if edge_type is None:
            continue
        if is_method_change(change):
            targets = pages_by_symbol.get(method_key(change.old_symbol), [])
        else:
            targets = (pages_by_symbol.get(change.old_symbol)
                       or pages_by_symbol.get(change.old_symbol.rsplit(".", 1)[-1], []))
        for target in targets:
            edges.setdefault((change.source_doc, target, edge_type), RawEdge(
                tenant=change.tenant, source_doc=change.source_doc, type=edge_type, target_doc=target,
                effective_date=None, effective_version=change.version, evidence_text=change.evidence,
                method=EdgeMethod.official_list, confidence=1.0))
    return list(edges.values())
