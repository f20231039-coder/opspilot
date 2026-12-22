"""One chunker for every corpus (docs/DESIGN.md A1).

The unit depends on the document's anchor scheme (ParsedDoc.anchors):
  paragraph - every anchored block starts a chunk (even when numbering restarts); blocks
              without an anchor continue the chunk before them (unnumbered lines, preamble)
  section   - consecutive blocks sharing their heading's anchor form one chunk
  none      - blocks group by their deepest heading section Tables and code are chunks of their own, never
split, with the sentence before them carried in the header as context. Long text splits at
sentence boundaries into `~1, ~2` parts.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from opspilot.common.contracts import Chunk, Document
from opspilot.ingest.parse.blocks import AnchorScheme, Block, ParsedDoc, slugify

_SENTENCE_END = re.compile(r"(?<=[.;:])\s+")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONTEXT_CHARS = 300
DEFAULT_MAX_CHARS = 2400


@dataclass
class _Group:
    anchor: str | None
    kind: Literal["text", "table", "code"]
    section_path: list[str]
    blocks: list[Block] = field(default_factory=list)
    context: str | None = None


def _when(doc: Document) -> str:
    if doc.version and not _ISO_DATE.match(doc.version):
        return f"v{doc.version}"
    if doc.issue_date:
        return doc.issue_date.isoformat()
    return doc.version or "undated"


def _header(doc: Document, group: _Group) -> str:
    path = list(group.section_path)
    if group.anchor and (not path or group.anchor != slugify(path[-1])):
        path.append(f"¶{group.anchor}")
    header = f"[{doc.source} | {doc.title} | {_when(doc)} | {' > '.join(path)}]"
    return f"{header}\nContext: {group.context}" if group.context else header


def _last_sentence(text: str) -> str:
    sentences = [s for s in _SENTENCE_END.split(text.strip()) if s]
    return (sentences[-1] if sentences else text)[-CONTEXT_CHARS:]


def _split(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.;])\s+", text):
        while len(sentence) > max_chars:  # a single overlong sentence: hard cut
            parts.append(sentence[:max_chars])
            sentence = sentence[max_chars:]
        if current and len(current) + 1 + len(sentence) > max_chars:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def _groups(blocks: list[Block], scheme: AnchorScheme) -> list[_Group]:
    groups: list[_Group] = []
    last_anchor: str | None = None
    last_sentence: str | None = None
    for block in blocks:
        if block.kind == "heading":
            continue  # headings are context (section_path), not content
        if block.kind in ("table", "code"):
            groups.append(_Group(block.anchor or last_anchor, block.kind, block.section_path, [block],
                                 last_sentence))
            continue
        current = groups[-1] if groups and groups[-1].kind == "text" else None
        if block.anchor is not None:
            if current is not None and current.anchor == block.anchor and scheme == "section":
                current.blocks.append(block)
            else:
                groups.append(_Group(block.anchor, "text", block.section_path, [block]))
            last_anchor = block.anchor
        elif current is not None and (scheme != "none" or current.section_path == block.section_path):
            current.blocks.append(block)
        else:
            groups.append(_Group(last_anchor, "text", block.section_path, [block]))
        last_sentence = _last_sentence(block.text)
    return groups


def chunk_document(doc: Document, parsed: ParsedDoc, *, max_chars: int = DEFAULT_MAX_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    used: set[str] = set()
    for group in _groups(parsed.blocks, parsed.anchors):
        key = group.anchor or "-".join(slugify(p) for p in group.section_path) or "preamble"
        base = f"{doc.doc_id}#{key}"
        chunk_id, n = base, 1
        while chunk_id in used:
            n += 1
            chunk_id = f"{base}-{n}"
        used.add(chunk_id)
        text = "\n".join(b.text for b in group.blocks)
        pieces = [text] if group.kind != "text" else _split(text, max_chars)
        header = _header(doc, group)
        for i, piece in enumerate(pieces, start=1):
            chunks.append(Chunk(
                chunk_id=chunk_id if len(pieces) == 1 else f"{chunk_id}~{i}",
                doc_id=doc.doc_id, tenant=doc.tenant, section_path=group.section_path,
                anchor=group.anchor, kind=group.kind, text=piece, header=header,
                page=group.blocks[0].page, language=group.blocks[0].language,
            ))
    return chunks
