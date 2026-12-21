"""Per-tenant release calendar: turns "as of v2.0" into a date the version graph understands."""

import re
from dataclasses import dataclass, field
from datetime import date

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAJOR = re.compile(r"^(\d+)(\.x)?$")  # "2", "v2", "2.x": a whole release line
KNOWN_SHOWN = 10  # newest labels listed in an unknown-version error


def _norm(label: str) -> str:
    return label.strip().removeprefix("v").removeprefix("V")


@dataclass(frozen=True)
class VersionCalendar:
    tenant: str
    releases: dict[str, date] = field(default_factory=dict)  # label ("1.10", "2.0", "2.x") -> date

    def resolve(self, as_of: date | str | None) -> date | None:
        """None -> None (latest); a date or ISO date string -> that date; a version label -> its release date."""
        if as_of is None or isinstance(as_of, date):
            return as_of
        text = as_of.strip()
        if _ISO_DATE.match(text):
            return date.fromisoformat(text)
        by_label = {_norm(k): v for k, v in self.releases.items()}
        if _norm(text) in by_label:
            return by_label[_norm(text)]
        line = _MAJOR.match(_norm(text))
        if line and (end := self._line_end(int(line.group(1)))):
            return end
        raise ValueError(f"unknown version '{as_of}' for {self.tenant}; known: {self._known()}")

    def _line_end(self, major: int) -> date | None:
        """The newest release of a major line while it was the current line. Maintenance releases that came
        out after the next major are left out, so "v1" never lands in the v2 era."""
        def major_of(label: str) -> int | None:
            first = re.match(r"\d+", _norm(label))
            return int(first.group()) if first else None
        later = [d for label, d in self.releases.items() if (m := major_of(label)) is not None and m > major]
        next_start = min(later, default=None)
        dates = [d for label, d in self.releases.items()
                 if major_of(label) == major and (next_start is None or d < next_start)]
        return max(dates, default=None)

    def _known(self) -> str:
        labels = sorted(self.releases, key=_version_key)
        if not labels:
            return "none"
        shown = ", ".join(labels[-KNOWN_SHOWN:])
        hidden = len(labels) - KNOWN_SHOWN
        return f"{shown} (and {hidden} more)" if hidden > 0 else shown

    def label_at(self, d: date) -> str | None:
        """The newest release out on date d."""
        out = [
            (when, _version_key(label), label) for label, when in self.releases.items() if when <= d
        ]
        return max(out)[2] if out else None


def _version_key(label: str) -> tuple[float, ...]:
    """'1.10' > '1.9'; 'x' sorts after every number of its series ('2.x' > '2.11')."""
    return tuple(float("inf") if p == "x" else float(p) for p in re.findall(r"\d+|x", _norm(label)))
