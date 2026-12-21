from datetime import date

import pytest

from opspilot.knowledge.asof import AsOfError, resolve_as_of
from opspilot.knowledge.version_graph.calendar import VersionCalendar

CAL = VersionCalendar("tenant_a", {"1.10": date(2022, 8, 30), "2.0": date(2023, 6, 30)})
EARLIEST = date(2022, 8, 30)


@pytest.mark.parametrize("raw", [None, "latest", "LATEST", "  ", ""])
def test_latest_means_no_date(raw):
    assert resolve_as_of(raw, CAL, earliest=EARLIEST) is None


def test_iso_date_and_date_objects():
    assert resolve_as_of("2024-01-31", CAL, earliest=EARLIEST) == date(2024, 1, 31)
    assert resolve_as_of(date(2024, 1, 31), CAL, earliest=EARLIEST) == date(2024, 1, 31)


def test_version_label_resolves_to_its_release_date():
    assert resolve_as_of("v1.10", CAL, earliest=EARLIEST) == date(2022, 8, 30)
    assert resolve_as_of("2.0", CAL, earliest=EARLIEST) == date(2023, 6, 30)


def test_unknown_version_lists_known_versions():
    with pytest.raises(AsOfError, match=r"unknown version 'v3'.*1\.10, 2\.0"):
        resolve_as_of("v3", CAL, earliest=EARLIEST)


@pytest.mark.parametrize("raw", ["31/01/2024", "2024-13-01", "2024-02-30", "yesterday"])
def test_malformed_strings_are_rejected_with_the_accepted_forms(raw):
    with pytest.raises(AsOfError, match="YYYY-MM-DD"):
        resolve_as_of(raw, CAL, earliest=EARLIEST)


def test_dates_before_the_first_document_are_rejected():
    with pytest.raises(AsOfError, match="before the earliest document \\(2022-08-30\\)"):
        resolve_as_of("2020-01-01", CAL, earliest=EARLIEST)
    assert resolve_as_of("2020-01-01", CAL, earliest=None) == date(2020, 1, 1)


def test_as_of_error_is_a_value_error():
    assert issubclass(AsOfError, ValueError)


LINES = VersionCalendar("tenant_a", {
    "1.10": date(2022, 8, 30), "1.10.9": date(2023, 6, 7), "2.0": date(2023, 6, 30),
    "1.10.13": date(2023, 9, 27),  # a v1 maintenance release after v2 came out: not "v1 as of then"
    "2.5": date(2023, 11, 13)})


@pytest.mark.parametrize("raw", ["v1", "V1", "1", "1.x"])
def test_a_bare_major_means_the_last_release_of_that_line_while_it_was_current(raw):
    assert resolve_as_of(raw, LINES, earliest=EARLIEST) == date(2023, 6, 7)


@pytest.mark.parametrize("raw", ["v2", "V2", "2"])
def test_the_current_major_means_its_newest_release(raw):
    assert resolve_as_of(raw, LINES, earliest=EARLIEST) == date(2023, 11, 13)


@pytest.mark.parametrize(("raw", "day"), [("Pydantic 1.10", date(2022, 8, 30)), ("pydantic v2", date(2023, 11, 13)),
                                          ("version 2.0", date(2023, 6, 30))])
def test_a_product_name_before_the_version_is_ignored(raw, day):
    assert resolve_as_of(raw, LINES, earliest=EARLIEST) == day


def test_a_year_after_a_month_is_not_read_as_a_version():
    with pytest.raises(AsOfError, match="YYYY-MM-DD"):
        resolve_as_of("March 2024", LINES, earliest=EARLIEST)
