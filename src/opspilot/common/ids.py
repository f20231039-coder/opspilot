"""doc_id builders (MEMORY.md conventions)."""

import re


def rbi_doc_id(rbi_serial: str) -> str:
    """'RBI/2025-26/101' -> 'rbi_2025-26_101'; 'RBI/DPSS/2025-26/141' -> 'rbi_dpss_2025-26_141'."""
    m = re.fullmatch(r"RBI/(?:([A-Z]{2,})/)?(\d{4}-\d{2})/(\d+)", rbi_serial.strip())
    if not m:
        raise ValueError(f"not an RBI serial number: {rbi_serial!r}")
    dept = f"{m.group(1).lower()}_" if m.group(1) else ""
    return f"rbi_{dept}{m.group(2)}_{m.group(3)}"


def npci_doc_id(oc_number: str, suffix: str = "") -> str:
    """('141', 'B') -> 'npci_upi_oc_141b'."""
    return f"npci_upi_oc_{int(oc_number)}{suffix.strip().lower()}"


def dept_doc_id(dept_ref: str) -> str:
    """Department reference -> 'rbi_<slug>' for documents without an RBI serial."""
    slug = re.sub(r"[^a-z0-9]+", "-", dept_ref.lower()).strip("-")
    return f"rbi_{slug}"
