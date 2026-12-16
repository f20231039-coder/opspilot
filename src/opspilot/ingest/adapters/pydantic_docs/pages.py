"""v1.10 docs pages -> their v2 counterparts, as version-history edges.

A v1 page is matched, in order, by the mkdocs `redirect_maps` (the project's own record of
where pages moved), by the same path, or by a file name unique among the v2 pages (concept
pages preferred over API reference). Matched pages are superseded by their v2 page in 2.0;
the rest are removed in 2.0.
"""

from collections import defaultdict
from pathlib import Path

import yaml

from opspilot.common.contracts import Document, EdgeMethod, EdgeType
from opspilot.knowledge.version_graph.raw_edges import RawEdge

MAJOR_VERSION = "2.0"
REMOVED_CONFIDENCE = 0.9
_REFERENCE_DIRS = ("api",)


class _MkdocsLoader(yaml.SafeLoader):
    """SafeLoader that reads mkdocs-only tags (`!ENV`, `!!python/name:`) as None: never imports or evaluates."""


_MkdocsLoader.add_multi_constructor("", lambda loader, suffix, node: None)  # any tag SafeLoader does not know


def load_redirects(mkdocs_yml: Path) -> dict[str, str]:
    if not mkdocs_yml.exists():
        return {}
    config = yaml.load(mkdocs_yml.read_text(encoding="utf-8"), Loader=_MkdocsLoader) or {}
    for plugin in config.get("plugins") or []:
        if isinstance(plugin, dict) and "redirects" in plugin:
            return dict((plugin["redirects"] or {}).get("redirect_maps") or {})
    return {}


def _path(doc: Document) -> str:
    return doc.attrs.get("path", "")


def _stem(rel: str) -> str:
    return rel.rsplit("/", 1)[-1].removesuffix(".md")


def match_pages(v1_docs: list[Document], v2_docs: list[Document], redirects: dict[str, str]) -> dict[str, str]:
    by_path = {_path(d): d.doc_id for d in v2_docs}
    by_stem: dict[str, list[Document]] = defaultdict(list)
    for d in v2_docs:
        by_stem[_stem(_path(d))].append(d)
    matches: dict[str, str] = {}
    for doc in v1_docs:
        rel = _path(doc)
        redirected = redirects.get(rel, "").split("#", 1)[0]
        if redirected in by_path:
            matches[doc.doc_id] = by_path[redirected]
        elif rel in by_path:
            matches[doc.doc_id] = by_path[rel]
        else:
            candidates = by_stem.get(_stem(rel), [])
            guides = [d for d in candidates if _path(d).split("/", 1)[0] not in _REFERENCE_DIRS]
            pick = guides if len(guides) == 1 else candidates if len(candidates) == 1 else []
            if pick:
                matches[doc.doc_id] = pick[0].doc_id
    return matches


def page_edges(v1_docs: list[Document], v2_docs: list[Document], redirects: dict[str, str], *,
               removed_by: str) -> list[RawEdge]:
    matches = match_pages(v1_docs, v2_docs, redirects)
    edges = []
    for doc in v1_docs:
        if doc.doc_id in matches:
            edges.append(RawEdge(
                tenant=doc.tenant, source_doc=matches[doc.doc_id], type=EdgeType.supersedes,
                target_doc=doc.doc_id, effective_date=None, effective_version=MAJOR_VERSION,
                evidence_text=f"{_path(doc)} -> v2 page", method=EdgeMethod.version_history, confidence=1.0))
        else:
            edges.append(RawEdge(
                tenant=doc.tenant, source_doc=removed_by, type=EdgeType.removed_in, target_doc=doc.doc_id,
                effective_date=None, effective_version=MAJOR_VERSION,
                evidence_text=f"{_path(doc)} has no v2 counterpart", method=EdgeMethod.version_history,
                confidence=REMOVED_CONFIDENCE))
    return edges
