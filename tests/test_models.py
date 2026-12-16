from datetime import date

import pytest
from helpers import make_meta
from pydantic import ValidationError

from opspilot.common.models import Edge, Status


def test_edge_official_list_confidence():
    with pytest.raises(ValidationError):
        Edge(source_doc="a", target_doc="b", type="repeals", effective_date=None,
             evidence_text="x", method="official_list", confidence=0.8)


def test_edge_official_list_ok():
    e = Edge(source_doc="a", target_doc="b", type="repeals", effective_date=date(2025, 11, 28),
             evidence_text="x", method="official_list", confidence=1.0)
    assert e.type == "repeals"


def test_docmeta_rejects_valid_to_before_valid_from():
    with pytest.raises(ValidationError):
        make_meta(valid_from=date(2025, 1, 1), valid_to=date(2024, 1, 1))


def test_docmeta_defaults_current():
    assert make_meta().status is Status.current
