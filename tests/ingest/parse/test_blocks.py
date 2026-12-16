import pytest

from opspilot.ingest.parse.blocks import detect_language, detect_para_id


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


def test_detect_language():
    assert detect_language("Know Your Customer") == "en"
    assert detect_language("अपने ग्राहक को जानिए") == "hi"
    assert detect_language("KYC norms / अपने ग्राहक को जानिए") == "mixed"
