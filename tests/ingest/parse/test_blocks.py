from opspilot.ingest.parse.blocks import ParsedDoc, build_blocks, detect_language, slugify


def test_detect_language():
    assert detect_language("Know Your Customer") == "en"
    assert detect_language("अपने ग्राहक को जानिए") == "hi"
    assert detect_language("KYC norms / अपने ग्राहक को जानिए") == "mixed"


def test_headings_build_section_paths():
    blocks = build_blocks([
        ("heading", "Validators", None, 1),
        ("text", "Intro", None),
        ("heading", "Field validators", None, 2),
        ("text", "Body", None),
        ("heading", "Model validators", None, 2),
        ("heading", "Serialization", None, 1),
        ("text", "More", None),
    ])
    paths = {b.text: b.section_path for b in blocks}
    assert paths["Intro"] == ["Validators"]
    assert paths["Field validators"] == ["Validators", "Field validators"]
    assert paths["Body"] == ["Validators", "Field validators"]
    assert paths["Model validators"] == ["Validators", "Model validators"]
    assert paths["More"] == ["Serialization"]
    assert blocks[0].level == 1 and blocks[1].level is None


def test_whitespace_collapsed_except_code_and_tables():
    blocks = build_blocks([
        ("text", "a   b\t c", None),
        ("code", "def f():\n    return 1", None),
        ("table", "| a |\n| --- |", None),
        ("text", "   ", None),
    ])
    assert [b.text for b in blocks] == ["a b c", "def f():\n    return 1", "| a |\n| --- |"]


def test_parsed_doc_language():
    doc = ParsedDoc(source_sha256="s", title="t", ok=True, failure_reason=None, used_ocr=False,
                    blocks=build_blocks([("text", "Know Your Customer", None), ("text", "अपने ग्राहक को जानिए", None)]))
    assert doc.language == "mixed"


def test_slugify_matches_mkdocs_toc():
    assert slugify("Field validators") == "field-validators"
    assert slugify("`field_validator` and `model_validator`") == "field_validator-and-model_validator"
    assert slugify("Changes to pydantic.BaseModel") == "changes-to-pydanticbasemodel"
