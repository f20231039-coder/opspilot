"""Markdown (MkDocs Material flavour) -> ParsedDoc.

Handles what documentation sites actually use: YAML front matter, ATX headings with
optional `{#id}` attributes, fenced code (kept whole, language tag kept), pipe tables,
admonitions (`!!! warning "Title"`, collapsible `???`), snippet includes (`--8<--`, kept
as a marker and never followed) and list items with continuation lines.

Anchors are heading slugs as MkDocs makes them; content blocks inherit the anchor of the
heading they sit under, so a citation can link straight to the section.
"""

import hashlib
import re

from opspilot.ingest.parse.blocks import Item, ParsedDoc, build_blocks, unique_slugs

_FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([\w+#.-]*)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ATTR_ID = re.compile(r"\s*\{[^}]*#([\w-]+)[^}]*\}\s*$")
_ADMONITION = re.compile(r'^(?:!!!|\?\?\?\+?)\s+([\w-]+)(?:\s+"([^"]*)")?\s*$')
_LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_SNIPPET = "--8<--"
_INDENT = "    "


def parse_markdown(text: str, *, title_hint: str | None = None) -> ParsedDoc:
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    body, meta_title = _split_front_matter(text)
    items = _items(_COMMENT.sub("", body).splitlines())

    slug = unique_slugs()
    anchored: list[Item] = []
    current: str | None = None
    for item in items:
        if item.kind == "heading":
            generated = slug(item.text)  # always advance the counter, as MkDocs does
            current = item.anchor or generated
        anchored.append(item._replace(anchor=current))
    blocks = build_blocks(anchored)

    h1 = next((b.text for b in blocks if b.kind == "heading" and b.level == 1), None)
    title = meta_title or h1 or title_hint or ""
    return ParsedDoc(source_sha256=sha, title=title, blocks=blocks, ok=bool(blocks),
                     failure_reason=None if blocks else "no_text", used_ocr=False, anchors="section")


def _split_front_matter(text: str) -> tuple[str, str | None]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text, None
    for end in range(1, len(lines)):
        if lines[end].strip() in {"---", "..."}:
            title = None
            for line in lines[1:end]:
                if m := re.match(r"^title:\s*(.+?)\s*$", line):
                    title = m.group(1).strip("'\"")
            return "\n".join(lines[end + 1:]), title
    return text, None  # unterminated: not front matter


def _starts_block(line: str) -> bool:
    s = line.strip()
    return bool(_LIST.match(line) or _FENCE.match(line) or _HEADING.match(line) or s.startswith("|")
                or _ADMONITION.match(s) or _SNIPPET in s)


def _is_fence_close(line: str, fence: str) -> bool:
    s = line.strip()
    return len(s) >= len(fence) and set(s) == {fence[0]}


def _items(lines: list[str]) -> list[Item]:
    items: list[Item] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            items.append(Item("text", " ".join(p.strip() for p in para)))
            para.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
        elif m := _FENCE.match(line):
            flush()
            indent, fence, lang = m.groups()
            body: list[str] = []
            i += 1
            while i < len(lines) and not _is_fence_close(lines[i], fence):
                body.append(lines[i].removeprefix(indent))
                i += 1
            i += 1  # closing fence (or end of document)
            items.append(Item("code", f"{fence}{lang}\n" + "\n".join(body) + f"\n{fence}"))
        elif m := _HEADING.match(line):
            flush()
            heading = m.group(2)
            anchor = None
            if attr := _ATTR_ID.search(heading):
                anchor = attr.group(1)
                heading = heading[:attr.start()]
            items.append(Item("heading", heading, level=len(m.group(1)), anchor=anchor))
            i += 1
        elif stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            items.append(Item("table", "\n".join(rows)))
        elif m := _ADMONITION.match(stripped):
            flush()
            kind, quoted = m.groups()
            title = kind.capitalize() if quoted is None else quoted
            body = []
            i += 1
            while i < len(lines) and (not lines[i].strip() or lines[i].startswith((_INDENT, "\t"))):
                body.append(lines[i].removeprefix(_INDENT) if lines[i].startswith(_INDENT)
                            else lines[i].removeprefix("\t"))
                i += 1
            inner = _items(body)
            if title:
                if inner and inner[0].kind == "text":
                    inner[0] = inner[0]._replace(text=f"{title}: {inner[0].text}")
                else:
                    inner.insert(0, Item("text", f"{title}:"))
            items.extend(inner)
        elif _SNIPPET in stripped:
            flush()
            items.append(Item("text", stripped))
            i += 1
        elif _LIST.match(line):
            flush()
            parts = [stripped]
            i += 1
            while i < len(lines):  # indented or "lazy" (unindented) continuation lines
                nxt = lines[i]
                if not nxt.strip() or _starts_block(nxt):
                    break
                parts.append(nxt.strip())
                i += 1
            items.append(Item("list", " ".join(parts)))
        else:
            para.append(line)
            i += 1
    flush()
    return items
