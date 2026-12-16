"""File-level parsing: RBI HTML pages natively, PDFs through Docling with an OCR fallback."""

import hashlib
from functools import lru_cache
from pathlib import Path

from opspilot.ingest.adapters.rbi_slice.crawler import decode_html
from opspilot.ingest.parse.blocks import BlockKind, ParsedDoc, number_blocks
from opspilot.ingest.parse.html_parser import parse_rbi_html

MIN_CHARS_PER_PAGE = 50  # below this a PDF page is treated as scanned
_SKIP_LABELS = {"page_header", "page_footer", "picture", "caption_noise"}


def parse_file(path: Path, *, ocr: bool = True) -> ParsedDoc:
    path = Path(path)
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if path.suffix.lower() in {".html", ".htm"}:
        return parse_rbi_html(decode_html(data), source_sha256=sha)
    if path.suffix.lower() == ".pdf":
        return _parse_pdf(path, sha, ocr=ocr)
    return ParsedDoc(source_sha256=sha, blocks=[], ok=False,
                     failure_reason=f"unsupported_type:{path.suffix}", used_ocr=False)


def _parse_pdf(path: Path, sha: str, *, ocr: bool) -> ParsedDoc:
    items, pages = _docling_items(path, do_ocr=False)
    used_ocr = False
    chars = sum(len(text) for _, text, _ in items)
    if ocr and chars < MIN_CHARS_PER_PAGE * max(pages, 1):
        items, pages = _docling_items(path, do_ocr=True)
        used_ocr = True
    blocks = number_blocks(items)
    if not blocks:
        return ParsedDoc(source_sha256=sha, blocks=[], ok=False, failure_reason="no_text",
                         used_ocr=used_ocr)
    return ParsedDoc(source_sha256=sha, blocks=blocks, ok=True, failure_reason=None,
                     used_ocr=used_ocr)


@lru_cache(maxsize=2)
def _converter(do_ocr: bool):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(do_ocr=do_ocr, do_table_structure=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def _docling_items(path: Path, *, do_ocr: bool) -> tuple[list[tuple[BlockKind, str, int | None]], int]:
    from docling_core.types.doc import TableItem, TextItem

    doc = _converter(do_ocr).convert(path).document
    items: list[tuple[BlockKind, str, int | None]] = []
    for item, _level in doc.iterate_items():
        page = item.prov[0].page_no if getattr(item, "prov", None) else None
        if isinstance(item, TableItem):
            items.append(("table", item.export_to_markdown(doc=doc), page))
        elif isinstance(item, TextItem):
            label = str(item.label.value if hasattr(item.label, "value") else item.label)
            if label in _SKIP_LABELS:
                continue
            kind: BlockKind = ("heading" if label in {"title", "section_header"}
                               else "list_item" if label == "list_item" else "para")
            text = item.text
            marker = getattr(item, "marker", None)
            if marker:  # Docling splits "1." / "(a)" off list items; paragraph ids need it back
                text = f"{marker} {text}"
            items.append((kind, text, page))
    return items, len(doc.pages)


def release_models() -> None:
    """Drop cached Docling converters (and their native model threads) before interpreter exit."""
    _converter.cache_clear()
