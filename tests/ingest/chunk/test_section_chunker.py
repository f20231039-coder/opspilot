from datetime import date

from helpers import FIXTURES, make_doc

from opspilot.ingest.adapters.rbi_slice.html_parser import parse_rbi_html
from opspilot.ingest.adapters.rbi_slice.numbering import number_blocks
from opspilot.ingest.chunk.section_chunker import chunk_document
from opspilot.ingest.parse.blocks import ParsedDoc, build_blocks
from opspilot.ingest.parse.markdown_parser import parse_markdown

FIX = FIXTURES / "rbi"
PA = make_doc(doc_id="rbi_dpss_2025-26_141", issue_date=date(2025, 9, 15),
               title="Master Direction on Regulation of Payment Aggregator (PA)")


def pa_chunks():
    parsed = parse_rbi_html((FIX / "md_12896.html").read_text(encoding="utf-8"), source_sha256="x")
    return chunk_document(PA, parsed)


def doc(items):
    return ParsedDoc(source_sha256="x", title="", ok=True, failure_reason=None, used_ocr=False,
                     blocks=number_blocks(build_blocks(items)), anchors="paragraph")


def test_header_and_para_id():
    c = next(c for c in pa_chunks() if c.anchor == "19")
    assert c.header.startswith("[RBI | Master Direction on Regulation of Payment Aggregator (PA) | 2025-09-15 | ")
    assert c.header.endswith(" > ¶19]") and "Repeal and Savings" in c.header
    assert c.chunk_id == "rbi_dpss_2025-26_141#19"
    assert c.text.startswith("19. The following circulars are hereby repealed")
    assert c.doc_id == "rbi_dpss_2025-26_141" and c.kind == "text"


def test_sub_items_are_their_own_chunks_with_ids():
    ids = [c.anchor for c in pa_chunks()]
    assert "19(a)" in ids and "7(a)(i)" in ids


def test_unnumbered_blocks_join_preceding_paragraph():
    chunks = chunk_document(PA, doc([("text", "3. The PA shall comply with:", None),
                                     ("list", "financial integrity;", None),
                                     ("list", "good reputation.", None)]))
    assert len(chunks) == 1 and "good reputation." in chunks[0].text


def test_preamble_is_one_chunk_without_para_id():
    chunks = chunk_document(PA, doc([("text", "RBI/DPSS/2025-26/141", None),
                                     ("text", "September 15, 2025", None),
                                     ("text", "1. These Directions shall be called ...", None)]))
    assert chunks[0].anchor is None and "September 15, 2025" in chunks[0].text
    assert chunks[1].anchor == "1"


def test_tables_are_separate_chunks():
    chunks = chunk_document(PA, doc([("text", "2. See the table.", None),
                                     ("table", "| a | b |\n| --- | --- |\n| 1 | 2 |", None)]))
    assert [c.kind for c in chunks] == ["text", "table"]
    assert chunks[1].anchor == "2"  # a table belongs to the paragraph it follows
    assert chunks[1].chunk_id == "rbi_dpss_2025-26_141#2-2"  # collision -> -2
    assert chunks[1].header.endswith("\nContext: See the table.")  # preceding sentence as context


def test_long_paragraph_splits_at_sentences():
    long = "5. " + " ".join(f"Sentence number {i} says something important." for i in range(150))
    chunks = chunk_document(PA, doc([("text", long, None)]), max_chars=2400)
    assert len(chunks) > 1 and all(len(c.text) <= 2400 for c in chunks)
    assert [c.chunk_id for c in chunks][:2] == ["rbi_dpss_2025-26_141#5~1", "rbi_dpss_2025-26_141#5~2"]
    assert all(c.text.rstrip().endswith(".") for c in chunks)


def test_chunk_ids_unique():
    ids = [c.chunk_id for c in pa_chunks()]
    assert len(ids) == len(set(ids))


def test_headings_are_context_not_chunks():
    chunks = pa_chunks()
    assert not any(c.text == "Repeal and Savings" for c in chunks)


GUIDE = make_doc(doc_id="pyd_2.x_validators", tenant="tenant_a", source="Pydantic", kind="doc_page",
                 title="Validators", version="2.x", refs=[], issue_date=None, attrs={})
MD = """# Validators

Intro text.

## Field validators

Use `@field_validator`.

More about field validators.

```python
@field_validator("x")
def check(cls, v):
    return v
```

## Model validators

Model text.
"""


def md_chunks(**kw):
    return chunk_document(GUIDE, parse_markdown(MD), **kw)


def test_markdown_groups_by_deepest_section():
    chunks = [c for c in md_chunks() if c.kind == "text"]
    assert [(c.anchor, c.text) for c in chunks] == [
        ("validators", "Intro text."),
        ("field-validators", "Use `@field_validator`.\nMore about field validators."),
        ("model-validators", "Model text."),
    ]
    assert chunks[1].section_path == ["Validators", "Field validators"]
    assert chunks[1].chunk_id == "pyd_2.x_validators#field-validators"


def test_markdown_header_has_version_and_section_path():
    c = next(c for c in md_chunks() if c.anchor == "model-validators")
    assert c.header == "[Pydantic | Validators | v2.x | Validators > Model validators]"


def test_code_block_whole_even_when_long():
    [code] = [c for c in md_chunks(max_chars=20) if c.kind == "code"]
    assert code.text.startswith("```python") and code.text.endswith("```")
    assert code.chunk_id == "pyd_2.x_validators#field-validators-2"
    assert "Context: More about field validators." in code.header


def test_markdown_chunk_ids_unique_and_tenant_set():
    chunks = md_chunks()
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert {c.tenant for c in chunks} == {"tenant_a"}


def test_anchorless_blocks_group_by_section():
    d = ParsedDoc(source_sha256="x", title="", ok=True, failure_reason=None, used_ocr=False,
                  blocks=build_blocks([("heading", "A", None, 1), ("text", "a1", None), ("text", "a2", None),
                                       ("heading", "B", None, 1), ("text", "b1", None)]))
    chunks = chunk_document(GUIDE, d)
    assert [(c.chunk_id, c.text) for c in chunks] == [("pyd_2.x_validators#a", "a1\na2"),
                                                      ("pyd_2.x_validators#b", "b1")]


def test_restarted_paragraph_numbers_stay_separate_chunks():
    chunks = chunk_document(PA, doc([("list", "1. Statistics of transactions.", None),
                                     ("list", "1. Declaration by the director.", None)]))
    assert [c.text for c in chunks] == ["1. Statistics of transactions.", "1. Declaration by the director."]
    assert [c.chunk_id for c in chunks] == ["rbi_dpss_2025-26_141#1", "rbi_dpss_2025-26_141#1-2"]
