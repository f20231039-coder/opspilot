"""The version graph: documents as nodes, typed change edges between them, derived validity.

Edge direction is the same for every type: `source_doc` states or causes the change, and
`target_doc` is the document it affects ("v2 page supersedes v1 page", "migration guide
renamed_to v1 page", "circular 100 withdraws circular 17").

Semantics (one table for every domain):

| edge type                         | effect on the target                                    |
|-----------------------------------|---------------------------------------------------------|
| supersedes, repeals               | closed at the edge's date, status superseded; source replaces it |
| removed_in                        | closed at the edge's date, status removed                |
| withdraws                         | closed at the edge's date, status withdrawn              |
| deprecated_in                     | stays valid, status deprecated (+ status_version)        |
| amends                            | stays valid, status amended                              |
| replaced_by, renamed_to           | stays valid; source is a replacement                     |
| addendum_to, references           | no effect                                                |

An edge's date is its effective_date, else its effective_version resolved through the
tenant's VersionCalendar, else (closing edges only) the date it was observed. The earliest
closing edge wins. Validity is the half-open interval [valid_from, valid_to).

Source-specific knowledge (how to name a document we only know by reference, extra lookup
keys, title normalisation) comes from the adapter through TargetNaming.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import networkx as nx

from opspilot.common.contracts import DocKind, Document, Edge, EdgeType, Status
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.raw_edges import RawEdge

CLOSING: dict[EdgeType, Status] = {
    EdgeType.supersedes: Status.superseded,
    EdgeType.repeals: Status.superseded,
    EdgeType.removed_in: Status.removed,
    EdgeType.withdraws: Status.withdrawn,
}
REPLACING = {EdgeType.supersedes, EdgeType.repeals, EdgeType.replaced_by, EdgeType.renamed_to}
STARTS_SOURCE = {EdgeType.supersedes}  # a newer version is valid from when it superseded the old


class TargetNaming(Protocol):
    def keys(self, doc: Document) -> list[str]:
        """Extra lookup keys for a document (matched against RawEdge.target_key)."""
        ...

    def title_key(self, title: str) -> str:
        """Normalised title used to match RawEdge.target_title."""
        ...

    def stub_id(self, raw: RawEdge) -> str:
        """doc_id for an edge target that is not in the corpus."""
        ...

    def stub(self, doc_id: str, raw: RawEdge, source: Document | None) -> Document:
        """Metadata-only document for a doc we know of but do not hold (never invent contents)."""
        ...


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


class DefaultNaming:
    """Source-neutral naming; adapters with their own id schemes supply their own."""

    def keys(self, doc: Document) -> list[str]:
        return []

    def title_key(self, title: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", title.lower())

    def stub_id(self, raw: RawEdge) -> str:
        if raw.target_doc:
            return raw.target_doc
        if raw.target_ref:
            return f"ref_{_slug(raw.target_ref)}"
        if raw.target_key:
            return f"key_{_slug(raw.target_key)}"
        return "title_" + hashlib.sha1((raw.target_title or "").encode("utf-8")).hexdigest()[:12]

    def stub(self, doc_id: str, raw: RawEdge, source: Document | None) -> Document:
        is_target = doc_id != raw.source_doc
        return Document(
            doc_id=doc_id, tenant=raw.tenant, source=source.source if source else "unknown",
            kind=DocKind.doc_page, title=(raw.target_title or raw.target_ref or doc_id) if is_target else doc_id,
            version=None, issue_date=None, refs=[raw.target_ref] if is_target and raw.target_ref else [],
            language="en", source_url="", fetched_at=None, sha256=None, provenance="metadata_only",
            topics=[],
        )


def _family(doc_id: str) -> str:
    """'x@2025-09-15' -> 'x': versions of one document share a family; only explicit edges link them."""
    return doc_id.split("@", 1)[0]


def _ref_key(ref: str) -> str:
    return re.sub(r"\s+", "", ref).lower()


@dataclass
class _Index:
    naming: TargetNaming
    by_key: dict[str, str]
    by_ref: dict[str, str]
    by_title: dict[str, str]

    @classmethod
    def of(cls, docs: list[Document], naming: TargetNaming) -> "_Index":
        idx = cls(naming, {}, {}, {})
        # Plain ids (the current version) win over doc_id@version ids for every key.
        for doc in sorted(docs, key=lambda d: "@" not in d.doc_id):
            idx.add(doc)
        return idx

    def add(self, doc: Document) -> None:
        for key in self.naming.keys(doc):
            self.by_key[key] = doc.doc_id
        for ref in doc.refs:
            self.by_ref[_ref_key(ref)] = doc.doc_id
        if doc.title:
            self.by_title[self.naming.title_key(doc.title)] = doc.doc_id

    def resolve(self, raw: RawEdge, known: set[str]) -> str | None:
        if raw.target_doc and raw.target_doc in known:
            return raw.target_doc
        if raw.target_key and raw.target_key in self.by_key:
            return self.by_key[raw.target_key]
        if raw.target_ref and _ref_key(raw.target_ref) in self.by_ref:
            return self.by_ref[_ref_key(raw.target_ref)]
        if raw.target_title and self.naming.title_key(raw.target_title) in self.by_title:
            return self.by_title[self.naming.title_key(raw.target_title)]
        return None


@dataclass(frozen=True)
class _Validity:
    valid_from: date | None
    valid_to: date | None
    status: Status
    status_version: str | None


class VersionGraph:
    def __init__(self, calendar: VersionCalendar) -> None:
        self.calendar = calendar
        self._g = nx.MultiDiGraph()
        self._unresolved: list[RawEdge] = []
        self._validity: dict[str, _Validity] = {}

    # ---------- building ----------
    @classmethod
    def build(cls, docs: list[Document], raw: list[RawEdge], calendar: VersionCalendar, *,
              naming: TargetNaming | None = None) -> "VersionGraph":
        naming = naming or DefaultNaming()
        graph = cls(calendar)
        for doc in docs:
            graph._g.add_node(doc.doc_id, doc=doc)
        index = _Index.of(docs, naming)
        for edge in raw:
            source = graph._doc_or_none(edge.source_doc)
            if source is None:
                graph._g.add_node(edge.source_doc, doc=naming.stub(edge.source_doc, edge, None))
            target = index.resolve(edge, set(graph._g.nodes))
            if target is not None and not edge.target_doc and _family(target) == _family(edge.source_doc):
                target = None  # matched another version of the source itself: the row names a different doc
            if target is None:
                target = naming.stub_id(edge)
                if target not in graph._g:
                    stub = naming.stub(target, edge, graph._doc_or_none(edge.source_doc))
                    graph._g.add_node(target, doc=stub)
                    index.add(stub)
                graph._unresolved.append(edge)
            if target == edge.source_doc:
                continue
            graph._add_edge(edge, target)
        graph._compute_validity()
        return graph

    def _doc_or_none(self, doc_id: str) -> Document | None:
        return self._g.nodes[doc_id]["doc"] if doc_id in self._g else None

    def _add_edge(self, raw: RawEdge, target: str) -> None:
        edge = Edge(source_doc=raw.source_doc, target_doc=target, type=raw.type,
                    effective_date=raw.effective_date, effective_version=raw.effective_version,
                    evidence_text=raw.evidence_text, method=raw.method, confidence=raw.confidence)
        self._g.add_edge(raw.source_doc, target, edge=edge, observed=raw.observed_date,
                         para=raw.target_para)

    def _when(self, edge: Edge) -> date | None:
        if edge.effective_date:
            return edge.effective_date
        try:
            return self.calendar.resolve(edge.effective_version)
        except ValueError:
            return None  # an edge naming an unknown release keeps its evidence but sets no date

    def _compute_validity(self) -> None:
        for doc_id in self._g.nodes:
            doc: Document = self._g.nodes[doc_id]["doc"]
            valid_from = doc.issue_date
            for _, _, data in self._g.out_edges(doc_id, data=True):
                if data["edge"].type in STARTS_SOURCE and (when := self._when(data["edge"])):
                    valid_from = when
            closing: list[tuple[date, Status, str | None]] = []
            deprecated: str | None | bool = False
            amended = False
            for _, _, data in self._g.in_edges(doc_id, data=True):
                edge: Edge = data["edge"]
                if edge.type in CLOSING:
                    end = self._when(edge) or data["observed"]
                    if end is not None:
                        closing.append((end, CLOSING[edge.type], edge.effective_version))
                elif edge.type is EdgeType.deprecated_in:
                    deprecated = edge.effective_version
                elif edge.type is EdgeType.amends:
                    amended = True
            if closing:
                valid_to, status, version = min(closing, key=lambda c: c[0])
            elif deprecated is not False:
                valid_to, status, version = None, Status.deprecated, deprecated
            else:
                valid_to, status, version = None, Status.amended if amended else Status.current, None
            self._validity[doc_id] = _Validity(valid_from, valid_to, status, version)

    # ---------- queries ----------
    def doc_ids(self) -> list[str]:
        return list(self._g.nodes)

    def document(self, doc_id: str) -> Document:
        """The document with its derived validity filled in."""
        v = self._validity[doc_id]
        return self._g.nodes[doc_id]["doc"].model_copy(update={
            "valid_from": v.valid_from, "valid_to": v.valid_to, "status": v.status,
            "status_version": v.status_version})

    def validity(self, doc_id: str) -> tuple[date | None, date | None, Status]:
        v = self._validity[doc_id]
        return v.valid_from, v.valid_to, v.status

    def is_valid(self, doc_id: str, as_of: date) -> bool:
        v = self._validity[doc_id]
        return (v.valid_from is None or v.valid_from <= as_of) and (v.valid_to is None or as_of < v.valid_to)

    def replacements(self, doc_id: str, as_of: date) -> list[str]:
        """Content documents that replaced this one (directly or down a chain), valid at as_of."""
        found: set[str] = set()
        frontier, seen = [doc_id], {doc_id}
        while frontier:
            current = frontier.pop()
            for source, _, data in self._g.in_edges(current, data=True):
                if data["edge"].type not in REPLACING or source in seen:
                    continue
                seen.add(source)
                if not self._g.nodes[source]["doc"].content_bearing:
                    continue
                if self.is_valid(source, as_of):
                    found.add(source)
                else:
                    frontier.append(source)
        return sorted(found)

    def history(self, doc_id: str) -> list[Edge]:
        edges = [d["edge"] for *_, d in self._g.in_edges(doc_id, data=True)]
        edges += [d["edge"] for *_, d in self._g.out_edges(doc_id, data=True)]
        return sorted(edges, key=lambda e: (e.effective_date is None, e.effective_date or date.min))

    def edge_count(self) -> int:
        return self._g.number_of_edges()

    def unresolved(self) -> list[RawEdge]:
        return list(self._unresolved)

    # ---------- persistence ----------
    def save(self, path: Path) -> None:
        data = {
            "calendar": {"tenant": self.calendar.tenant,
                         "releases": {k: v.isoformat() for k, v in self.calendar.releases.items()}},
            "docs": [self._g.nodes[n]["doc"].model_dump(mode="json") for n in self._g.nodes],
            "edges": [{"edge": d["edge"].model_dump(mode="json"),
                       "observed": d["observed"].isoformat() if d["observed"] else None,
                       "para": d["para"]} for *_, d in self._g.edges(data=True)],
            "unresolved": [r.model_dump(mode="json") for r in self._unresolved],
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "VersionGraph":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        cal = data["calendar"]
        graph = cls(VersionCalendar(cal["tenant"], {k: date.fromisoformat(v) for k, v in cal["releases"].items()}))
        for d in data["docs"]:
            doc = Document.model_validate(d)
            graph._g.add_node(doc.doc_id, doc=doc)
        for e in data["edges"]:
            edge = Edge.model_validate(e["edge"])
            observed = date.fromisoformat(e["observed"]) if e["observed"] else None
            graph._g.add_edge(edge.source_doc, edge.target_doc, edge=edge, observed=observed, para=e["para"])
        graph._unresolved = [RawEdge.model_validate(r) for r in data["unresolved"]]
        graph._compute_validity()
        return graph
