"""PDFs through Docling, with an OCR fallback for scanned pages. Source-neutral."""

import hashlib
from functools import lru_cache
from pathlib import Path

from opspilot.ingest.parse.blocks import Item, ParsedDoc, build_blocks

MIN_CHARS_PER_PAGE = 50  # below this a PDF page is treated as scanned
_SKIP_LABELS = {"page_header", "page_footer", "picture", "caption_noise"}


def parse_pdf(path: Path, *, ocr: bool = True) -> ParsedDoc:
    path = Path(path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    items, pages = _docling_items(path, do_ocr=False)
    used_ocr = False
    chars = sum(len(i.text) for i in items)
    if ocr and chars < MIN_CHARS_PER_PAGE * max(pages, 1):
        items, pages = _docling_items(path, do_ocr=True)
        used_ocr = True
    blocks = build_blocks(items)
    title = next((b.text for b in blocks if b.kind == "heading"), "")
    return ParsedDoc(source_sha256=sha, title=title, blocks=blocks, ok=bool(blocks),
                     failure_reason=None if blocks else "no_text", used_ocr=used_ocr)


@lru_cache(maxsize=2)
def _converter(do_ocr: bool):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(do_ocr=do_ocr, do_table_structure=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def _docling_items(path: Path, *, do_ocr: bool) -> tuple[list[Item], int]:
    from docling_core.types.doc import TableItem, TextItem

    doc = _converter(do_ocr).convert(path).document
    items: list[Item] = []
    for item, _level in doc.iterate_items():
        page = item.prov[0].page_no if getattr(item, "prov", None) else None
        if isinstance(item, TableItem):
            items.append(Item("table", item.export_to_markdown(doc=doc), page))
        elif isinstance(item, TextItem):
            label = str(item.label.value if hasattr(item.label, "value") else item.label)
            if label in _SKIP_LABELS:
                continue
            text = item.text
            marker = getattr(item, "marker", None)
            if marker:  # Docling splits "1." / "(a)" off list items; paragraph ids need it back
                text = f"{marker} {text}"
            if label == "title":
                items.append(Item("heading", text, page, level=1))
            elif label == "section_header":
                items.append(Item("heading", text, page, level=getattr(item, "level", 1) + 1))
            else:
                items.append(Item("list" if label == "list_item" else "text", text, page))
    return items, len(doc.pages)


def release_models() -> None:
    """Drop cached Docling converters (and their native model threads) before interpreter exit."""
    _converter.cache_clear()
