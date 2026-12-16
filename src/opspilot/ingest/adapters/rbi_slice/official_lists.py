"""Ground-truth edges from RBI's own structured records (confidence 1.0).

- Repeal provisions inside a direction ("19. The following circulars are hereby repealed: a. ..."),
  including annexure tables headed "List of circulars repealed ...".
- The Department of Regulation's withdrawn-circulars list (contains the RBI/2025-26/100 annex).
- Modification annexes of amending circulars (Directions | Paragraph | Extant | Modified).
"""

import html as html_lib
import re
from datetime import date
from urllib.parse import parse_qs, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from opspilot.common.contracts import Document, EdgeMethod, EdgeType
from opspilot.ingest.adapters.rbi_slice.metadata import parse_date
from opspilot.ingest.adapters.rbi_slice.numbering import detect_para_id
from opspilot.ingest.adapters.rbi_slice.ref_number import extract_ref_numbers
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.raw_edges import RawEdge

_PAGES = ("notificationuser.aspx", "fs_notification.aspx", "bs_viewmasdirections.aspx",
          "bs_circularindexdisplay.aspx")
_REPEAL = re.compile(
    r"\b(hereby repealed|stands? repealed|are repealed|is repealed|shall stand repealed"
    r"|hereby withdrawn|stands? withdrawn)\b", re.IGNORECASE)
_LETTERED = re.compile(r"^\(?([a-z]{1,4})[.)]\s")
CONSOLIDATION_DOC = "rbi_2025-26_100"
CONSOLIDATION_DATE = date(2025, 11, 28)
DOR_LIST_DOC = "rbi_withdrawn_list_dor"


def page_id(url: str) -> int | None:
    """RBI page id of a circular / master direction link, else None."""
    parts = urlsplit(html_lib.unescape(url))
    if not parts.path.lower().endswith(_PAGES):
        return None
    query = {k.lower(): v for k, v in parse_qs(parts.query).items()}
    if "histid" in query or "id" not in query:
        return None
    try:
        return int(query["id"][0])
    except ValueError:
        return None


def _text(node: LexborNode) -> str:
    return re.sub(r"\s+", " ", node.text(separator=" ")).strip()


def _ref_or_none(text: str) -> str | None:
    refs = extract_ref_numbers(text)
    return refs[0].normalized if refs else None


_COMMUNICATED = re.compile(r"(communicated|conveyed|announced)\s+(vide|in|through|by)(\s+(the\s+)?circular)?\s*$",
                          re.IGNORECASE)


def _link_edges(node: LexborNode, source: Document, evidence: str) -> list[RawEdge]:
    edges = []
    text, cursor = _text(node), 0
    for a in node.css("a"):
        pid = page_id(a.attributes.get("href") or "")
        label = _text(a)
        at = text.find(label, cursor) if label else -1
        before = text[max(0, at - 60):at] if at >= 0 else ""
        cursor = at + len(label) if at >= 0 else cursor
        if pid is None or _COMMUNICATED.search(before):
            continue  # "repealed, as communicated vide circular X": X announced the repeal, it is not repealed
        edges.append(RawEdge(
            tenant=source.tenant, source_doc=source.doc_id, type=EdgeType.repeals,
            target_key=f"page:{pid}",
            target_ref=_ref_or_none(label), target_title=label or None,
            effective_date=source.issue_date, evidence_text=evidence[:400],
            method=EdgeMethod.official_list, confidence=1.0,
        ))
    return edges


def repeal_section_edges(page_html: str, source: Document) -> list[RawEdge]:
    tree = LexborHTMLParser(page_html)
    edges: list[RawEdge] = []
    in_repeal = False      # inside a numbered paragraph that repeals things
    pending_table = False  # a "List of circulars repealed" heading was just seen
    for node in tree.root.traverse():
        tag = node.tag
        if tag == "p":
            text = _text(node)
            is_heading = "head" in (node.attributes.get("class") or "")
            if is_heading:
                pending_table = "repealed" in text.lower() or "withdrawn" in text.lower()
                in_repeal = False
            elif detect_para_id(text, None):
                in_repeal = bool(_REPEAL.search(text))
                if in_repeal:
                    edges += _link_edges(node, source, text)
            elif in_repeal and _LETTERED.match(text):
                edges += _link_edges(node, source, text)
        elif tag == "table" and pending_table:
            pending_table = False
            for row in node.css("tr"):
                edges += _link_edges(row, source, _text(row))
    return _dedupe(edges)


def withdrawn_dor_edges(
    page_html: str, *, tenant: str, fetched: date,
    consolidation_doc: str = CONSOLIDATION_DOC, consolidation_date: date = CONSOLIDATION_DATE,
) -> list[RawEdge]:
    """Rows: S No | Circular Number | Title | Date (the circular's own date).

    Rows dated before the consolidation date are the RBI/2025-26/100 annex. Later rows were
    withdrawn by instruments the list does not name: no effective date, only when we saw it.
    """
    edges: list[RawEdge] = []
    for row in LexborHTMLParser(page_html).css("tr"):
        cells = row.css("td")
        if len(cells) < 4:
            continue
        number, title, row_date = _text(cells[1]), _text(cells[2]), parse_date(_text(cells[3]))
        if not number:
            continue
        link = cells[1].css_first("a")
        pid = page_id(link.attributes.get("href") or "") if link is not None else None
        in_annex = row_date is not None and row_date < consolidation_date
        edges.append(RawEdge(
            tenant=tenant,
            source_doc=consolidation_doc if in_annex else DOR_LIST_DOC,
            type=EdgeType.withdraws,
            target_ref=_ref_or_none(number) or number,
            target_key=f"page:{pid}" if pid is not None else None,
            target_title=title or None,
            effective_date=consolidation_date if in_annex else None,
            observed_date=None if in_annex else fetched,
            evidence_text=_text(row)[:400],
            method=EdgeMethod.official_list,
            confidence=1.0,
        ))
    return _dedupe(edges)


def modification_annex_edges(parsed: ParsedDoc, source: Document) -> list[RawEdge]:
    """Paragraph-level `amends` edges from 'Directions | Paragraph | Extant | Modified' tables."""
    edges: list[RawEdge] = []
    for block in parsed.blocks:
        if block.kind != "table":
            continue
        rows = [[c.strip() for c in line.strip().strip("|").split("|")]
                for line in block.text.splitlines() if not line.startswith("| ---")]
        if not rows or len(rows[0]) < 3:
            continue
        header = [h.lower() for h in rows[0]]
        if not ("paragraph" in header[1] and any("modified" in h or "extant" in h for h in header)):
            continue
        current_title = ""
        for cells in rows[1:]:
            if len(cells) < 2:
                continue
            current_title = cells[0] or current_title
            para = cells[1] or None
            if not current_title:
                continue
            edges.append(RawEdge(
                tenant=source.tenant, source_doc=source.doc_id, type=EdgeType.amends,
                target_title=current_title,
                target_para=para, effective_date=source.issue_date,
                evidence_text=" | ".join(cells)[:400], method=EdgeMethod.official_list,
                confidence=1.0,
            ))
    return _dedupe(edges)


def _dedupe(edges: list[RawEdge]) -> list[RawEdge]:
    seen: set[tuple] = set()
    out = []
    for e in edges:
        key = (e.source_doc, e.type, e.target_key or e.target_ref or e.target_title, e.target_para)
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out
