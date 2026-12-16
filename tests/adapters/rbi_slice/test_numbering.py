import pytest

from opspilot.ingest.adapters.rbi_slice.numbering import detect_para_id, number_blocks
from opspilot.ingest.parse.blocks import build_blocks


@pytest.mark.parametrize("text,parent,expected", [
    ("3. The PPI issuers shall...", None, "3"),
    ("6.1 Full-KYC PPIs ...", None, "6.1"),
    ("19. The following circulars are hereby repealed", "18", "19"),
    ("(a) the holder ...", "6.1", "6.1(a)"),
    ("a. A.P. (DIR Series) Circular No. 17", "19", "19(a)"),
    ("(b) the issuer ...", "6.1(a)", "6.1(b)"),
    ("(ii) where ...", "6.1(a)", "6.1(a)(ii)"),
    ("(i) where ...", "6.1(a)", "6.1(a)(i)"),
    ("i. The person has a record of fairness", "7(a)", "7(a)(i)"),   # RBI style: "i." not "(i)"
    ("ii. The person has not been", "7(a)(i)", "7(a)(ii)"),
    ("i. A PA shall also", "7(h)", "7(i)"),   # after (h), "i." is the next letter
    ("The Reserve Bank has ...", "6.1", None),
    ("2025-26 is the year", None, None),
    ("2016 onwards the rules", None, None),
])
def test_detect_para_id(text, parent, expected):
    assert detect_para_id(text, parent) == expected



def test_number_blocks_sets_anchors_and_carries_sub_items():
    blocks = number_blocks(build_blocks([
        ("heading", "Repeal and Savings", None, 2),
        ("text", "19. The following circulars are hereby repealed", None),
        ("list", "(a) Circular one", None),
        ("table", "| 19. not a paragraph |", None),
    ]))
    assert [b.anchor for b in blocks] == [None, "19", "19(a)", None]
    assert blocks[1].section_path == ["Repeal and Savings"]
