from datetime import date

import pytest

from opspilot.knowledge.version_graph.calendar import VersionCalendar

CAL = VersionCalendar("tenant_a", {"1.10": date(2022, 8, 31), "2.0": date(2023, 6, 30)})


def test_calendar_resolves_label_date_and_rejects_unknown():
    assert CAL.resolve(None) is None
    assert CAL.resolve(date(2024, 1, 1)) == date(2024, 1, 1)
    assert CAL.resolve("2024-01-01") == date(2024, 1, 1)
    assert CAL.resolve("1.10") == date(2022, 8, 31)
    assert CAL.resolve("v2.0") == CAL.resolve("V2.0") == date(2023, 6, 30)
    with pytest.raises(ValueError, match=r"unknown version 'v3' for tenant_a; known: 1.10, 2.0"):
        CAL.resolve("v3")


def test_empty_calendar_only_takes_dates():
    cal = VersionCalendar("tenant_b", {})
    assert cal.resolve("2025-11-28") == date(2025, 11, 28)
    with pytest.raises(ValueError, match="known: none"):
        cal.resolve("2.0")


def test_label_at():
    assert CAL.label_at(date(2023, 1, 1)) == "1.10"
    assert CAL.label_at(date(2023, 6, 30)) == "2.0"
    assert CAL.label_at(date(2020, 1, 1)) is None
