"""Parsed-document blocks, paragraph numbering and language detection."""

import re
from typing import Literal

from pydantic import BaseModel

from opspilot.common.contracts import Language

BlockKind = Literal["heading", "para", "table", "list_item"]


class Block(BaseModel):
    kind: BlockKind
    text: str
    para_id: str | None
    page: int | None
    language: Language


class ParsedDoc(BaseModel):
    source_sha256: str
    blocks: list[Block]
    ok: bool
    failure_reason: str | None
    used_ocr: bool


# "3. The ...", "6.1 Full-KYC ...", "19. The following ..." (at most 3 digits, so years don't match)
_NUMBERED = re.compile(r"^(\d{1,3}(?:\.\d{1,3})*)\.?\s+(?=[A-Z(\"'“])")
_LETTERED = re.compile(r"^\(?([a-z])[.)]\s+")
_ROMAN = re.compile(r"^\(?([ivx]{1,5})[.)]\s+")


def _base(parent: str) -> str:
    return parent.split("(", 1)[0]


def _letter_group(parent: str) -> str | None:
    m = re.match(r"^[\d.]+(\([a-z]\))", parent)
    return m.group(1) if m else None


def detect_para_id(text: str, parent: str | None) -> str | None:
    """Paragraph number of a block, resolving (a)/(ii) sub-items against the enclosing paragraph."""
    text = text.strip()
    if m := _NUMBERED.match(text):
        return m.group(1)
    if parent is None:
        return None
    roman = _ROMAN.match(text)
    letter_group = _letter_group(parent)
    # "(i)"/"i." is a roman numeral inside a lettered item, except right after item (h),
    # where it is simply the next letter. Outside lettered items a single "i" is a letter.
    if roman and roman.group(1) in {"i", "v", "x"} and letter_group == "(h)" and roman.group(1) == "i":
        roman = None
    if roman and (len(roman.group(1)) > 1 or letter_group):
        if letter_group:
            return f"{_base(parent)}{letter_group}({roman.group(1)})"
        return f"{_base(parent)}({roman.group(1)})"
    if m := _LETTERED.match(text):
        return f"{_base(parent)}({m.group(1)})"
    return None


_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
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


def number_blocks(items: list[tuple[str, str, int | None]]) -> list[Block]:
    """(kind, text, page) items -> Blocks with paragraph ids carried through sub-items."""
    blocks: list[Block] = []
    parent: str | None = None
    for kind, text, page in items:
        text = re.sub(r"[ \t\r\f\v]+", " ", text).strip()
        if not text:
            continue
        para_id = detect_para_id(text, parent) if kind != "table" else None
        if para_id:
            parent = para_id
        blocks.append(Block(kind=kind, text=text, para_id=para_id, page=page,
                            language=detect_language(text)))
    return blocks
