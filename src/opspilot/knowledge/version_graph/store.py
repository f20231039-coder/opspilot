"""The amendment graph: documents as nodes, amends/repeals/withdraws/supersedes as edges."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import networkx as nx

from opspilot.common.contracts import DocKind, Document, Edge, EdgeType, Status
from opspilot.common.ids import dept_doc_id, rbi_doc_id
from opspilot.ingest.adapters.rbi_slice.official_lists import page_id
from opspilot.knowledge.version_graph.raw_edges import RawEdge

CLOSING = {EdgeType.repeals: Status.superseded, EdgeType.supersedes: Status.superseded,
           EdgeType.withdraws: Status.withdrawn}
REPLACING = {EdgeType.repeals, EdgeType.supersedes}


def _ref_key(ref: str) -> str:
    return re.sub(r"\s+", "", ref).lower()


def _title_key(title: str) -> str:
    title = re.sub(r"\(\s*updated as on[^)]*\)", "", title, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", "", title.lower())


@dataclass
class _Index:
    by_page: dict[int, str]
    by_ref: dict[str, str]
    by_title: dict[str, str]

    @classmethod
    def of(cls, metas: list[Document]) -> "_Index":
        idx = cls({}, {}, {})
        # Plain ids (the current version) win over doc_id@date versions for every key.
        for meta in sorted(metas, key=lambda m: "@" not in m.doc_id):
            idx.add(meta)
        return idx

    def add(self, meta: Document) -> None:
        if (pid := page_id(meta.source_url)) is not None:
            self.by_page[pid] = meta.doc_id
        for ref in meta.refs:
            self.by_ref[_ref_key(ref)] = meta.doc_id
        if meta.title:
            self.by_title[_title_key(meta.title)] = meta.doc_id

    def resolve(self, raw: RawEdge, known: set[str]) -> str | None:
        if raw.target_doc and raw.target_doc in known:
            return raw.target_doc
        if raw.target_page_id is not None and raw.target_page_id in self.by_page:
            return self.by_page[raw.target_page_id]
        if raw.target_ref and _ref_key(raw.target_ref) in self.by_ref:
            return self.by_ref[_ref_key(raw.target_ref)]
        if raw.target_title and _title_key(raw.target_title) in self.by_title:
            return self.by_title[_title_key(raw.target_title)]
        return None


def _stub(doc_id: str, *, tenant: str, source: str, ref: str | None = None,
          title: str | None = None, pid: int | None = None) -> Document:
    """Metadata-only node for a document we know of but do not hold (never invent contents)."""
    url = f"https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id={pid}&Mode=0" if pid else ""
    return Document(
        doc_id=doc_id, tenant=tenant, source=source,
        kind=DocKind.notice_list if "withdrawn_list" in doc_id else DocKind.circular,
        version=None, refs=[ref] if ref else [], issue_date=None,
        title=title or ref or doc_id, language="en", source_url=url, fetched_at=None,
        sha256=None, provenance="metadata_only", topics=[],
        content_bearing="withdrawn_list" not in doc_id,
    )


def _stub_id(raw: RawEdge) -> str:
    if raw.target_ref:
        try:
            return rbi_doc_id(raw.target_ref)
        except ValueError:
            return dept_doc_id(raw.target_ref)
    if raw.target_page_id is not None:
        return f"rbi_page_{raw.target_page_id}"
    if raw.target_doc:
        return raw.target_doc
    digest = hashlib.sha1((raw.target_title or "").encode("utf-8")).hexdigest()[:12]
    return f"rbi_title_{digest}"


class AmendmentGraph:
    def __init__(self) -> None:
        self._g = nx.MultiDiGraph()
        self._unresolved: list[RawEdge] = []
        self._validity: dict[str, tuple[date | None, date | None, Status]] = {}

    # ---------- building ----------
    @classmethod
    def build(cls, metas: list[Document], raw: list[RawEdge]) -> "AmendmentGraph":
        graph = cls()
        for meta in metas:
            graph._g.add_node(meta.doc_id, meta=meta)
        index = _Index.of(metas)
        owner = {"tenant": metas[0].tenant, "source": metas[0].source} if metas else {
            "tenant": "unknown", "source": "unknown"}
        for edge in raw:
            if edge.source_doc not in graph._g:
                graph._g.add_node(edge.source_doc, meta=_stub(edge.source_doc, **owner))
            target = index.resolve(edge, set(graph._g.nodes))
            if target is None:
                target = _stub_id(edge)
                if target not in graph._g:
                    stub = _stub(target, **owner, ref=edge.target_ref, title=edge.target_title,
                                 pid=edge.target_page_id)
                    graph._g.add_node(target, meta=stub)
                    index.add(stub)
                graph._unresolved.append(edge)
            if target == edge.source_doc:
                continue
            graph._add_edge(edge, target)
        graph._compute_validity()
        return graph

    def _add_edge(self, raw: RawEdge, target: str) -> None:
        edge = Edge(source_doc=raw.source_doc, target_doc=target, type=raw.type,
                    effective_date=raw.effective_date, effective_version=raw.effective_version,
                    evidence_text=raw.evidence_text,
                    method=raw.method, confidence=raw.confidence)
        self._g.add_edge(raw.source_doc, target, edge=edge, observed=raw.observed_date,
                         para=raw.target_para)

    def _compute_validity(self) -> None:
        for doc_id in self._g.nodes:
            meta: Document = self._g.nodes[doc_id]["meta"]
            valid_from = meta.issue_date
            # A later version starts when it superseded the previous one.
            for _, _, data in self._g.out_edges(doc_id, data=True):
                if data["edge"].type is EdgeType.supersedes and data["edge"].effective_date:
                    valid_from = data["edge"].effective_date
            closing: list[tuple[date, Status]] = []
            amended = False
            for _, _, data in self._g.in_edges(doc_id, data=True):
                edge: Edge = data["edge"]
                if edge.type in CLOSING:
                    end = edge.effective_date or data["observed"]
                    if end is not None:
                        closing.append((end, CLOSING[edge.type]))
                elif edge.type is EdgeType.amends:
                    amended = True
            if closing:
                valid_to, status = min(closing, key=lambda c: c[0])
            else:
                valid_to, status = None, Status.amended if amended else Status.current
            self._validity[doc_id] = (valid_from, valid_to, status)

    # ---------- queries ----------
    def doc_ids(self) -> list[str]:
        return list(self._g.nodes)

    def meta(self, doc_id: str) -> Document:
        valid_from, valid_to, status = self._validity[doc_id]
        return self._g.nodes[doc_id]["meta"].model_copy(
            update={"valid_from": valid_from, "valid_to": valid_to, "status": status})

    def validity(self, doc_id: str) -> tuple[date | None, date | None, Status]:
        return self._validity[doc_id]

    def is_valid(self, doc_id: str, as_of: date) -> bool:
        valid_from, valid_to, _ = self._validity[doc_id]
        return (valid_from is None or valid_from <= as_of) and (valid_to is None or as_of < valid_to)

    def replacements(self, doc_id: str, as_of: date) -> list[str]:
        """Documents that replaced this one (directly or down a chain) and are valid at as_of."""
        found: set[str] = set()
        frontier, seen = [doc_id], {doc_id}
        while frontier:
            current = frontier.pop()
            for source, _, data in self._g.in_edges(current, data=True):
                if data["edge"].type not in REPLACING or source in seen:
                    continue
                seen.add(source)
                if not self._g.nodes[source]["meta"].content_bearing:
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

    def unresolved(self) -> list[RawEdge]:
        return list(self._unresolved)

    # ---------- persistence ----------
    def save(self, path: Path) -> None:
        data = {
            "metas": [self._g.nodes[n]["meta"].model_dump(mode="json") for n in self._g.nodes],
            "edges": [{"edge": d["edge"].model_dump(mode="json"),
                       "observed": d["observed"].isoformat() if d["observed"] else None,
                       "para": d["para"]} for *_, d in self._g.edges(data=True)],
            "unresolved": [r.model_dump(mode="json") for r in self._unresolved],
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "AmendmentGraph":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        graph = cls()
        for m in data["metas"]:
            meta = Document.model_validate(m)
            graph._g.add_node(meta.doc_id, meta=meta)
        for e in data["edges"]:
            edge = Edge.model_validate(e["edge"])
            observed = date.fromisoformat(e["observed"]) if e["observed"] else None
            graph._g.add_edge(edge.source_doc, edge.target_doc, edge=edge, observed=observed,
                              para=e["para"])
        graph._unresolved = [RawEdge.model_validate(r) for r in data["unresolved"]]
        graph._compute_validity()
        return graph
