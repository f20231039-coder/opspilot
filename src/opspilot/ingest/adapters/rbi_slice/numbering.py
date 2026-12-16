"""RBI paragraph numbering: "19.", "6.1", "(a)", "(ii)" become block anchors like 19(a)(ii)."""

import re

from opspilot.ingest.parse.blocks import Block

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


def number_blocks(blocks: list[Block]) -> list[Block]:
    """Fill each block's anchor with its paragraph id, carried through sub-items."""
    out: list[Block] = []
    parent: str | None = None
    for block in blocks:
        para_id = detect_para_id(block.text, parent) if block.kind not in {"table", "code"} else None
        if para_id:
            parent = para_id
        out.append(block.model_copy(update={"anchor": para_id}))
    return out
