"""Parser for RBI HTML document pages (www.rbi.org.in), keeping paragraph numbers and tables."""

import re

from selectolax.lexbor import LexborHTMLParser, LexborNode

from opspilot.ingest.adapters.rbi_slice.numbering import number_blocks
from opspilot.ingest.parse.blocks import Item, ParsedDoc, build_blocks

_CONTAINERS = {"div", "span", "td", "th", "tr", "tbody", "thead", "ul", "ol", "center",
               "font", "blockquote", "section", "article", "b", "strong", "i", "em", "u"}
_SKIP_TEXT = ("Previous Versions",)
HEAD_CLASS_LEVEL = 2  # <p class="head"> section headings sit under the page title


def _text(node: LexborNode) -> str:
    return re.sub(r"\s+", " ", node.text(separator=" ")).strip()


def table_to_markdown(table: LexborNode) -> str:
    rows = []
    for tr in table.css("tr"):
        cells = [_text(c).replace("|", "/") for c in tr.css("td, th")]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    if len(rows) > 1:
        width = rows[0].count("|") - 1
        rows.insert(1, "|" + " --- |" * width)
    return "\n".join(rows)


def _walk(node: LexborNode, out: list[Item]) -> None:
    for child in node.iter():
        tag = child.tag
        if tag == "table":
            md = table_to_markdown(child)
            if md:
                out.append(Item("table", md))
        elif tag in {"p", "h1", "h2", "h3", "h4", "h5", "h6"}:
            text = _text(child)
            if not text or any(s in text for s in _SKIP_TEXT):
                continue
            if tag.startswith("h"):
                out.append(Item("heading", text, level=int(tag[1])))
            elif "head" in (child.attributes.get("class") or ""):
                out.append(Item("heading", text, level=HEAD_CLASS_LEVEL))
            else:
                out.append(Item("text", text))
        elif tag == "li":
            out.append(Item("list", _text(child)))
        elif tag in _CONTAINERS:
            _walk(child, out)


def parse_rbi_html(html: str, *, source_sha256: str) -> ParsedDoc:
    tree = LexborHTMLParser(html)
    tables = tree.css("table.tablebg")
    if not tables:
        return ParsedDoc(source_sha256=source_sha256, title="", blocks=[], ok=False,
                         failure_reason="no_document_table", used_ocr=False)
    root = max(tables, key=lambda t: len(t.text(strip=True)))
    content = root.css_first("table.td")
    items: list[Item] = []
    if content is not None:
        for cell in content.css("td"):
            if _same(_owner_table(cell), content):
                _walk(cell, items)
    else:
        for cell in root.css("td"):
            if _same(_owner_table(cell), root):
                _walk(cell, items)
    blocks = number_blocks(build_blocks(items))
    title = next((b.text for b in blocks if b.kind == "heading"), "")
    return ParsedDoc(source_sha256=source_sha256, title=title, blocks=blocks, ok=bool(blocks), anchors="paragraph",
                     failure_reason=None if blocks else "no_text", used_ocr=False)


def _owner_table(cell: LexborNode) -> LexborNode | None:
    node = cell.parent
    while node is not None and node.tag != "table":
        node = node.parent
    return node


def _same(a: LexborNode | None, b: LexborNode) -> bool:
    # selectolax creates a new wrapper object on every access; compare the underlying node.
    return a is not None and a.mem_id == b.mem_id
