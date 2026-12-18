"""Make retrieved evidence version-correct before an answer is written.

For each retrieved chunk whose document is not in force at `as_of`, search again restricted to
the documents the version graph says replaced it, and swap in the best hit. Deprecated documents
stay (they still apply) with a note. Timeline questions keep every version. API changes named
in the question (from the change index) become notes such as
"`validator` was deprecated in v2.0; use `field_validator`".
"""

import re
from dataclasses import dataclass, field
from datetime import date

from opspilot.common.contracts import Citation, Document, Status
from opspilot.knowledge.retriever import SearchResult
from opspilot.knowledge.version_graph.changes import ApiChange, ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph

_CODE = re.compile(r"`@?([A-Za-z_][\w.]*)(?:\(\))?`")
_IDENT = re.compile(r"(?<![\w.])@?([A-Za-z_]\w*(?:\.\w+)+|[a-z]+_[a-z_]+\w*)")
_CAMEL = re.compile(r"(?<![\w.])([A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*)")  # ConstrainedInt, BaseSettings
_DUNDER = re.compile(r"(?<!\w)(__[a-z]\w*__)")  # __fields__, __root__
ANCHORS = 2        # at most this many passages added for code symbols named in the question
LINKED_DOCS = 3    # history questions: at most this many other versions added from the version graph


@dataclass
class ResolvedEvidence:
    chunks: list[SearchResult]
    swapped: list[tuple[str, str]] = field(default_factory=list)  # (out-of-date doc, replacement doc)
    notes: list[str] = field(default_factory=list)


def _v(version: str | None) -> str:
    return f"v{version}" if version else "a later release"


def status_note(doc: Document) -> str | None:
    if doc.status is Status.current or doc.status is Status.amended:
        return None
    if doc.status is Status.deprecated:
        return f"deprecated in {_v(doc.status_version)}"
    when = doc.valid_to.isoformat() if doc.valid_to else None
    if doc.status_version and when:
        return f"{doc.status} in v{doc.status_version} ({when})"
    if doc.status_version:
        return f"{doc.status} in v{doc.status_version}"
    return f"{doc.status} {when}" if when else str(doc.status)


def _document(result: SearchResult, graph: VersionGraph | None) -> Document:
    if graph is not None and result.document.doc_id in graph.doc_ids():
        return graph.document(result.document.doc_id)
    return result.document


def citation_for(result: SearchResult, graph: VersionGraph | None) -> Citation:
    doc = _document(result, graph)
    return Citation(doc_id=doc.doc_id, title=doc.title, version=doc.version,
                    section=" > ".join(result.chunk.section_path) or None, url=doc.source_url,
                    issue_date=doc.issue_date, status=doc.status, status_note=status_note(doc))


def change_note(change: ApiChange) -> str:
    old, new, v = f"`{change.old_symbol}`", f"`{change.new_symbol}`", _v(change.version)
    if change.change == "renamed":
        return f"{old} was renamed to {new} in {v}" if change.new_symbol else f"{old} was renamed in {v}"
    if change.change == "deprecated":
        return f"{old} was deprecated in {v}; use {new}" if change.new_symbol else f"{old} was deprecated in {v}"
    if change.change == "removed":
        return f"{old} was removed in {v}"
    return f"{old} changed behaviour in {v}"


def query_symbols(query: str) -> list[str]:
    found = [*_CODE.findall(query), *_IDENT.findall(query), *_CAMEL.findall(query), *_DUNDER.findall(query)]
    return list(dict.fromkeys(found))


def _valid(graph: VersionGraph, doc_id: str, day: date) -> bool:
    return doc_id not in graph.doc_ids() or graph.is_valid(doc_id, day)


_HISTORY = re.compile(
    r"\b(?:how\s+(?:did|has|have|was|were)\b.*\b(?:chang|amend|evolv|updat|revis|replac|develop)\w*"
    r"|what\s+(?:changed|happened\s+to)"
    r"|(?:chang|differ)\w*\s+(?:between|from)"
    r"|\b(?:history|timeline|evolution)\s+of"
    r"|over\s+time|compare\s+v?\S+\s+(?:and|with|to)\s+v?\S+"
    r"|(?:amended|updated|revised|changed)\s+since)",
    re.IGNORECASE)


def wants_history(question: str) -> bool:
    """A question about how something changed over versions (answered with history, not only the current rule)."""
    return bool(_HISTORY.search(question))


def resolve_versions(results: list[SearchResult], graph: VersionGraph, changes: ChangeIndex, retriever, *,
                     tenant: str, as_of: date | None, query: str, keep: int,
                     timeline: bool = False) -> ResolvedEvidence:
    day = as_of or date.today()
    out = ResolvedEvidence(chunks=[])
    seen: set[str] = set()

    def add(result: SearchResult) -> None:
        if result.chunk.chunk_id not in seen:
            seen.add(result.chunk.chunk_id)
            out.chunks.append(result)

    for result in results:
        doc_id = result.document.doc_id
        doc = _document(result, graph)
        if timeline or _valid(graph, doc_id, day):
            add(result)
            if doc.status is Status.deprecated and not timeline:
                note = f"{doc.title} is deprecated in {_v(doc.status_version)}"
                if note not in out.notes:
                    out.notes.append(note)
            continue
        replacements = graph.replacements(doc_id, day)
        hits = retriever.search(query, tenant=tenant, as_of=as_of, k=keep, doc_ids=replacements) if replacements else []
        fresh = next((h for h in hits if h.chunk.chunk_id not in seen), None)
        if fresh is not None:
            add(fresh)
            out.swapped.append((doc_id, fresh.document.doc_id))
        else:
            out.notes.append(f"{doc.title} ({_v(doc.version)}) is not in force as of {day.isoformat()}: "
                             f"{status_note(doc) or 'out of date'}")
    symbols = query_symbols(query)
    for symbol in symbols:
        for change in changes.lookup(symbol):
            note = change_note(change)
            if note not in out.notes:
                out.notes.append(note)
    extra = _symbol_evidence(symbols, changes, graph, retriever, tenant=tenant, as_of=as_of, day=day,
                             query=query, seen=seen)
    if timeline:
        extra += _linked_versions(out.chunks + extra, graph, retriever, tenant=tenant, query=query, seen=seen)
    extra = extra[: max(keep - 1, 0)]
    out.chunks = out.chunks[: keep - len(extra)] + extra  # added passages always survive the cap
    return out


def _symbol_evidence(symbols: list[str], changes: ChangeIndex, graph: VersionGraph, retriever, *, tenant: str,
                     as_of: date | None, day: date, query: str, seen: set[str]) -> list[SearchResult]:
    """A passage about each code symbol the question names: from the document that records its change
    (when that document was in force on the date asked), else a valid passage that contains the name."""
    found: list[SearchResult] = []
    for symbol in symbols:
        if len(found) >= ANCHORS:
            break
        records = changes.lookup(symbol)
        sources = sorted({c.source_doc for c in records if _valid(graph, c.source_doc, day)})
        if records and not sources:
            continue  # the change came later than the date asked
        terms = " ".join(dict.fromkeys([symbol, *(c.new_symbol for c in records if c.new_symbol)]))
        if sources:
            hits = retriever.search(terms, tenant=tenant, as_of=as_of, k=3, doc_ids=sources)
        else:
            hits = [h for h in retriever.search(f"{symbol} {query}", tenant=tenant, as_of=as_of, k=5)
                    if symbol in h.chunk.text]
        hit = next((h for h in hits if h.chunk.chunk_id not in seen), None)
        if hit is not None:
            seen.add(hit.chunk.chunk_id)
            found.append(hit)
    return found


def _linked_versions(chunks: list[SearchResult], graph: VersionGraph, retriever, *, tenant: str, query: str,
                     seen: set[str]) -> list[SearchResult]:
    """History questions: the best passage from other versions of the retrieved documents, found by walking
    the version graph up to two links away (e.g. v2 page -> v1 page -> migration guide)."""
    known = graph.doc_ids()
    have = {r.document.doc_id for r in chunks}
    frontier, linked = [d for d in have if d in known], []
    for _ in range(2):
        nxt = []
        for doc_id in frontier:
            for e in graph.history(doc_id):
                other = e.target_doc if e.source_doc == doc_id else e.source_doc
                if other in have or other in linked or other not in known or not graph.document(other).content_bearing:
                    continue
                linked.append(other)
                nxt.append(other)
        frontier = nxt
    found: list[SearchResult] = []
    for doc_id in linked[:LINKED_DOCS]:
        hit = next((h for h in retriever.search(query, tenant=tenant, as_of=None, k=1, doc_ids=[doc_id],
                                                include_superseded=True) if h.chunk.chunk_id not in seen), None)
        if hit is not None:
            seen.add(hit.chunk.chunk_id)
            found.append(hit)
    return found
