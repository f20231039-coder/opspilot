"""Reference-number extraction for RBI and NPCI documents."""

import re
from dataclasses import dataclass
from typing import Literal

RefKind = Literal["rbi_serial", "dept_ref", "npci_oc"]


@dataclass(frozen=True)
class RefNumber:
    kind: RefKind
    raw: str
    normalized: str


_RBI_SERIAL = re.compile(r"\bRBI/(?:[A-Z]{2,}/)?\d{4}-\d{2}/\d+\b")
# e.g. CO.DPSS.POLC.No.S-955/02-30-010/2025-26 ; DBR.AML.BC.No.81/14.01.001/2015-16
_DEPT_REF = re.compile(
    r"\b[A-Z]{2,}(?:\.[A-Za-z]+)*\.No\.\s?[A-Z0-9-]+/[\d.\-]+(?:/[\d.\-]+)*/\d{4}-\d{2}\b"
)
# e.g. NPCI/UPI/OC-95/2020-21 ; NPCI/UPI/OC No. 95/2020-21
_NPCI_FULL = re.compile(r"\bNPCI/[A-Z]+/OC(?:[\s-]|\s?No\.\s?)?\d+\s?[A-Z]?/\d{4}-\d{2}\b")
# e.g. OC 107 A ; OC-141B ; OC 197
_NPCI_SHORT = re.compile(r"\bOC[\s-]?(\d{1,4})(?:\s?([A-Z]))?\b")

_DASHES = str.maketrans({"–": "-", "—": "-", "‑": "-"})


def _normalize_short(m: re.Match) -> str:
    return f"OC-{int(m.group(1))}{m.group(2) or ''}"


def extract_ref_numbers(text: str) -> list[RefNumber]:
    """All reference numbers in order of first appearance, deduplicated on the normalized form."""
    text = text.translate(_DASHES)
    found: list[tuple[int, int, RefNumber]] = []
    for kind, pattern in (("rbi_serial", _RBI_SERIAL), ("dept_ref", _DEPT_REF),
                          ("npci_oc", _NPCI_FULL)):
        for m in pattern.finditer(text):
            raw = m.group(0)
            norm = re.sub(r"\s+", "", raw) if kind != "dept_ref" else raw.replace(" ", "")
            found.append((m.start(), m.end(), RefNumber(kind, raw, norm)))
    for m in _NPCI_SHORT.finditer(text):
        found.append((m.start(), m.end(), RefNumber("npci_oc", m.group(0), _normalize_short(m))))

    # Longest match wins where matches overlap (e.g. the OC inside a full NPCI ref).
    found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
    result: list[RefNumber] = []
    seen: set[str] = set()
    last_end = -1
    for start, end, ref in found:
        if start < last_end:
            continue
        last_end = end
        if ref.normalized not in seen:
            seen.add(ref.normalized)
            result.append(ref)
    return result


def parse_npci_oc(raw: str) -> tuple[str, str]:
    """'OC 107 A' -> ('107', 'a'); 'NPCI/UPI/OC-95/2020-21' -> ('95', '')."""
    m = re.search(r"OC(?:[\s-]|\s?No\.\s?)?(\d{1,4})\s?([A-Za-z])?(?![A-Za-z])", raw.translate(_DASHES))
    if not m:
        raise ValueError(f"not an NPCI OC reference: {raw!r}")
    return str(int(m.group(1))), (m.group(2) or "").lower()
