"""Parsed-document blocks: the source-neutral shape every parser produces.

Headings carry a level; every block carries the heading path it sits under. Anchors are
filled by whoever knows the source's addressing scheme (heading slugs for Markdown,
paragraph numbers for numbered regulations).
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Literal, NamedTuple

from pydantic import BaseModel

from opspilot.common.contracts import Language

BlockKind = Literal["heading", "text", "list", "table", "code"]
# How a document's anchors work, so chunking never has to guess:
#   section   - content blocks carry their heading's anchor (Markdown docs)
#   paragraph - each numbered block carries its own paragraph id; numbering may restart (RBI)
#   none      - no anchors; structure comes from headings only (plain PDFs)
AnchorScheme = Literal["section", "paragraph", "none"]
_VERBATIM: set[BlockKind] = {"code", "table"}


class Block(BaseModel):
    kind: BlockKind
    text: str
    level: int | None  # heading level (1 = top); None for non-headings
    section_path: list[str]  # enclosing heading texts, outermost first (a heading includes itself)
    anchor: str | None
    page: int | None
    language: Language


class ParsedDoc(BaseModel):
    source_sha256: str
    title: str
    blocks: list[Block]
    ok: bool
    failure_reason: str | None
    used_ocr: bool
    anchors: AnchorScheme = "none"

    @property
    def language(self) -> Language:
        languages = {b.language for b in self.blocks}
        if "mixed" in languages or {"en", "hi"} <= languages:
            return "mixed"
        return "hi" if languages == {"hi"} else "en"


class Item(NamedTuple):
    """What a parser emits before section paths are worked out."""

    kind: BlockKind
    text: str
    page: int | None = None
    level: int | None = None
    anchor: str | None = None


def build_blocks(items: Iterable[Sequence]) -> list[Block]:
    """Items (kind, text, page[, level[, anchor]]) -> Blocks with section paths.

    Whitespace is collapsed in prose, kept in code and tables; empty items are dropped.
    """
    blocks: list[Block] = []
    stack: list[tuple[int, str]] = []  # (level, heading text)
    for raw in items:
        item = Item(*raw)
        if item.kind in _VERBATIM:
            text = item.text.strip("\n").rstrip()
        else:
            text = re.sub(r"[ \t\r\f\v]+", " ", item.text).strip()
        if not text.strip():
            continue
        level = None
        if item.kind == "heading":
            level = item.level or 1
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
        blocks.append(Block(kind=item.kind, text=text, level=level,
                            section_path=[t for _, t in stack], anchor=item.anchor,
                            page=item.page, language=detect_language(text)))
    return blocks


def slugify(text: str) -> str:
    """Heading anchor as Python-Markdown's toc extension (used by MkDocs) makes it."""
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", text)


def unique_slugs() -> Callable[[str], str]:
    """A slug maker that de-duplicates like MkDocs: usage, usage_1, usage_2."""
    seen: Counter[str] = Counter()

    def make(text: str) -> str:
        slug = slugify(text)
        n = seen[slug]
        seen[slug] += 1
        return slug if n == 0 else f"{slug}_{n}"

    return make


_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")


def detect_language(text: str) -> Language:
    """By words, not characters: Devanagari vowel signs would otherwise inflate Hindi."""
    words = text.split()
    hi = sum(1 for w in words if _DEVANAGARI.search(w))
    en = sum(1 for w in words if _LATIN.search(w) and not _DEVANAGARI.search(w))
    total = hi + en
    if total == 0 or hi / total <= 0.1:
        return "en"
    if en / total <= 0.1:
        return "hi"
    return "mixed"
