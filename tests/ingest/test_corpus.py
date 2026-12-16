from helpers import make_meta

from opspilot.ingest.corpus import load_metas, load_parsed, save_metas, save_parsed
from opspilot.ingest.parse.blocks import Block, ParsedDoc


def test_metas_round_trip(tmp_path):
    metas = [make_meta(), make_meta(doc_id="rbi_2025-26_100", topics=[])]
    save_metas(metas, data_dir=tmp_path)
    assert load_metas(data_dir=tmp_path) == metas


def test_parsed_round_trip(tmp_path):
    doc = ParsedDoc(source_sha256="s", ok=True, failure_reason=None, used_ocr=False,
                    blocks=[Block(kind="para", text="1. Hi", para_id="1", page=None, language="en")])
    save_parsed("rbi_2025-26_101", doc, data_dir=tmp_path)
    assert load_parsed("rbi_2025-26_101", data_dir=tmp_path) == doc


def test_load_metas_missing_is_empty(tmp_path):
    assert load_metas(data_dir=tmp_path) == []
