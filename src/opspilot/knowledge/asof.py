"""The user's "as of" (a date, a release label or "latest") -> a date, checked at the boundary.

Every message here is shown to the person who typed the value, so each says what was wrong
and what is accepted.
"""

import re
from datetime import date

from opspilot.knowledge.version_graph.calendar import VersionCalendar

_ISO_SHAPE = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")
_VERSION_SHAPE = re.compile(r"^[vV]?\d+(\.(\d+|x))*([a-z]+\d*)?$")
# "Pydantic 1.10", "version 2.0": words before a version. A 4-digit number is a year, not a version.
_PREFIXED = re.compile(r"^(?:[A-Za-z][\w-]*\s+)+([vV]?\d{1,3}(?:\.(?:\d+|x))*(?:[a-z]+\d*)?)$")
_LATEST = {"", "latest", "now", "current"}
ACCEPTED = "a date as YYYY-MM-DD, a release such as v2.0, or 'latest'"


AS_OF_ERROR = "invalid as_of: "  # prefix of the tool error, so agents can tell it from other failures


class AsOfError(ValueError):
    """An as_of value the user must correct."""


def _prefixed(text: str) -> str | None:
    found = _PREFIXED.match(text)
    return found.group(1) if found else None


def resolve_as_of(raw: str | date | None, calendar: VersionCalendar, *, earliest: date | None) -> date | None:
    """None/"latest" -> None (no date filter); a date or label -> a date no earlier than `earliest`."""
    if raw is None:
        return None
    if isinstance(raw, date):
        when = raw
    else:
        text = raw.strip()
        if text.lower() in _LATEST:
            return None
        if _ISO_SHAPE.match(text):
            try:
                when = date.fromisoformat("-".join(p.zfill(2) for p in text.split("-")))
            except ValueError:
                raise AsOfError(f"'{text}' is not a real date; use {ACCEPTED}") from None
        elif label := text if _VERSION_SHAPE.match(text) else _prefixed(text):
            try:
                when = calendar.resolve(label)
            except ValueError as e:
                raise AsOfError(str(e)) from None
        else:
            raise AsOfError(f"could not read as_of '{text}'; use {ACCEPTED}")
    if earliest is not None and when is not None and when < earliest:
        raise AsOfError(f"as_of {when.isoformat()} is before the earliest document "
                        f"({earliest.isoformat()}); nothing was in force then")
    return when
