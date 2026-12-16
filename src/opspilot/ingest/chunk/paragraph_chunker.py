"""Paragraph-level chunks (DESIGN.md A1): one numbered paragraph per chunk, tables whole."""

import re
from dataclasses import dataclass, field

from opspilot.common.contracts import Chunk, Document
from opspilot.ingest.parse.blocks import Block, ParsedDoc

_SENTENCE_END = re.compile(r"(?<=[.;])\s+")


@dataclass
class _Group:
    para_id: str | None
    kind: str
    blocks: list[Block] = field(default_factory=list)


def _header(meta: Document, para_id: str | None) -> str:
    when = meta.issue_date.isoformat() if meta.issue_date else "undated"
    para = f"¶{para_id}" if para_id else "preamble"
    return f"[{meta.source} | {meta.title} | {para} | {when}]"


def _split(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts, current = [], ""
    for sentence in _SENTENCE_END.split(text):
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


def _groups(blocks: list[Block]) -> list[_Group]:
    groups: list[_Group] = []
    last_para: str | None = None
    for block in blocks:
        if block.kind == "heading":
            continue  # headings are context, not content
        if block.kind == "table":
            groups.append(_Group(last_para, "table", [block]))
        elif block.para_id is not None:
            last_para = block.para_id
            groups.append(_Group(block.para_id, "para", [block]))
        elif groups and groups[-1].kind == "para":
            groups[-1].blocks.append(block)
        else:
            groups.append(_Group(last_para, "para", [block]))
    return groups


def chunk_document(meta: Document, parsed: ParsedDoc, *, max_chars: int = 2400) -> list[Chunk]:
    chunks: list[Chunk] = []
    used: set[str] = set()
    for group in _groups(parsed.blocks):
        text = "\n".join(b.text for b in group.blocks)
        base = f"{meta.doc_id}#{group.para_id or 'preamble'}"
        if group.kind == "table":
            base += "-table"
        chunk_id, n = base, 1
        while chunk_id in used:  # e.g. two tables after one paragraph
            n += 1
            chunk_id = f"{base}+{n}"
        used.add(chunk_id)
        pieces = [text] if group.kind == "table" else _split(text, max_chars)
        for i, piece in enumerate(pieces, start=1):
            chunks.append(Chunk(
                chunk_id=chunk_id if len(pieces) == 1 else f"{chunk_id}~{i}",
                doc_id=meta.doc_id, tenant=meta.tenant, section_path=[], anchor=group.para_id,
                kind="table" if group.kind == "table" else "text",
                text=piece, header=_header(meta, group.para_id),
                page=group.blocks[0].page, language=group.blocks[0].language,
            ))
    return chunks
