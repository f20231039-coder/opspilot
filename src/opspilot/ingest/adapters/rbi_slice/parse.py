"""RBI files -> ParsedDoc: HTML pages natively, PDFs through the generic Docling parser."""

import hashlib
from pathlib import Path

from opspilot.ingest.adapters.rbi_slice.crawler import decode_html
from opspilot.ingest.adapters.rbi_slice.html_parser import parse_rbi_html
from opspilot.ingest.adapters.rbi_slice.numbering import number_blocks
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.ingest.parse.docling_parser import parse_pdf


def parse_file(path: Path, *, ocr: bool = True) -> ParsedDoc:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".html", ".htm"}:
        data = path.read_bytes()
        return parse_rbi_html(decode_html(data), source_sha256=hashlib.sha256(data).hexdigest())
    if suffix == ".pdf":
        doc = parse_pdf(path, ocr=ocr)
        return doc.model_copy(update={"blocks": number_blocks(doc.blocks), "anchors": "paragraph"})
    return ParsedDoc(source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), title="", blocks=[],
                     ok=False, failure_reason=f"unsupported_type:{path.suffix}", used_ocr=False)
