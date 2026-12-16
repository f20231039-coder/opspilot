"""Version chains from RBI's own "Previous Versions" history (doc_id@<date> -> next version)."""

import itertools
from collections import defaultdict

from opspilot.common.contracts import Document, EdgeMethod, EdgeType
from opspilot.ingest.adapters.rbi_slice.metadata import version_date_of
from opspilot.knowledge.version_graph.raw_edges import RawEdge


def version_edges(metas: list[Document]) -> list[RawEdge]:
    groups: dict[str, list[Document]] = defaultdict(list)
    for meta in metas:
        groups[meta.doc_id.split("@", 1)[0]].append(meta)
    edges: list[RawEdge] = []
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=version_date_of)
        for older, newer in itertools.pairwise(group):
            edges.append(RawEdge(
                tenant=newer.tenant, source_doc=newer.doc_id, type=EdgeType.supersedes, target_doc=older.doc_id,
                effective_date=version_date_of(newer),
                evidence_text=f"RBI version history: {newer.title}",
                method=EdgeMethod.official_list, confidence=1.0,
            ))
    return edges
