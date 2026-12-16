from datetime import date

from helpers import FIXTURES, make_meta

from opspilot.ingest.chunk.paragraph_chunker import chunk_document
from opspilot.ingest.parse.blocks import ParsedDoc, number_blocks
from opspilot.ingest.parse.html_parser import parse_rbi_html

FIX = FIXTURES / "rbi"
PA = make_meta(doc_id="rbi_dpss_2025-26_141", issue_date=date(2025, 9, 15),
               subject="Master Direction on Regulation of Payment Aggregator (PA)")


def pa_chunks():
    parsed = parse_rbi_html((FIX / "md_12896.html").read_text(encoding="utf-8"), source_sha256="x")
    return chunk_document(PA, parsed)


def doc(items):
    return ParsedDoc(source_sha256="x", ok=True, failure_reason=None, used_ocr=False,
                     blocks=number_blocks(items))


def test_header_and_para_id():
    c = next(c for c in pa_chunks() if c.para_id == "19")
    assert c.header == "[RBI | Master Direction on Regulation of Payment Aggregator (PA) | ¶19 | 2025-09-15]"
    assert c.text.startswith("19. The following circulars are hereby repealed")
    assert c.doc_id == "rbi_dpss_2025-26_141" and c.kind == "para"


def test_sub_items_are_their_own_chunks_with_ids():
    ids = [c.para_id for c in pa_chunks()]
    assert "19(a)" in ids and "7(a)(i)" in ids


def test_unnumbered_blocks_join_preceding_paragraph():
    chunks = chunk_document(PA, doc([("para", "3. The PA shall comply with:", None),
                                     ("list_item", "financial integrity;", None),
                                     ("list_item", "good reputation.", None)]))
    assert len(chunks) == 1 and "good reputation." in chunks[0].text


def test_preamble_is_one_chunk_without_para_id():
    chunks = chunk_document(PA, doc([("para", "RBI/DPSS/2025-26/141", None),
                                     ("para", "September 15, 2025", None),
                                     ("para", "1. These Directions shall be called ...", None)]))
    assert chunks[0].para_id is None and "September 15, 2025" in chunks[0].text
    assert chunks[1].para_id == "1"


def test_tables_are_separate_chunks():
    chunks = chunk_document(PA, doc([("para", "2. See the table.", None),
                                     ("table", "| a | b |\n| --- | --- |\n| 1 | 2 |", None)]))
    assert [c.kind for c in chunks] == ["para", "table"]
    assert chunks[1].para_id == "2"  # a table belongs to the paragraph it follows


def test_long_paragraph_splits_at_sentences():
    long = "5. " + " ".join(f"Sentence number {i} says something important." for i in range(150))
    chunks = chunk_document(PA, doc([("para", long, None)]), max_chars=2400)
    assert len(chunks) > 1 and all(len(c.text) <= 2400 for c in chunks)
    assert [c.chunk_id for c in chunks][:2] == ["rbi_dpss_2025-26_141#5~1", "rbi_dpss_2025-26_141#5~2"]
    assert all(c.text.rstrip().endswith(".") for c in chunks)


def test_chunk_ids_unique():
    ids = [c.chunk_id for c in pa_chunks()]
    assert len(ids) == len(set(ids))


def test_headings_are_context_not_chunks():
    chunks = pa_chunks()
    assert not any(c.text == "Repeal and Savings" for c in chunks)
