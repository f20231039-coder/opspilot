"""HISTORY.md -> releases, the version calendar, release-note documents and regex edges.

Calendar labels (stable releases only; pre-releases are not as_of labels):
  "2.14.4", "2.0", "1.10.0"  exact versions -> their release date
  "2.14", "1.10"             a minor        -> its first stable release
  "2.x", "1.x"               a series       -> its latest stable release

Release-note edges are regex edges (confidence 0.7) and only target pages of an *older*
series than the release (a 2.y note can mark a v1.10 page; the pinned 2.x docs already
describe the state after every 2.y release, so they are never closed by a note).
"""

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date

from opspilot.common.contracts import DocKind, Document, EdgeMethod, EdgeType
from opspilot.ingest.adapters.pydantic_docs.migration import symbol
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.ingest.parse.markdown_parser import parse_markdown
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.raw_edges import RawEdge

REGEX_CONFIDENCE = 0.7
_HEADING = re.compile(r"^##\s+v?(\d+\.\d+(?:\.\d+)?(?:(?:a|b|rc)\d+)?)\s+\((\d{4}-\d{2}-\d{2})\)\s*$")
_PRERELEASE = re.compile(r"(?:a|b|rc)\d+$")
_REMOVE = re.compile(r"^Remove(?:d)?\s+(?:the\s+)?(?:deprecated\s+)?(`[^`]+`)", re.IGNORECASE)
_DEPRECATE = re.compile(r"^Deprecate(?:d)?\s+(?:the\s+)?(`[^`]+`)", re.IGNORECASE)


@dataclass(frozen=True)
class Release:
    version: str
    date: date
    items: list[str] = field(default_factory=list)  # top-level bullets, continuation lines joined
    body: str = ""

    @property
    def prerelease(self) -> bool:
        return bool(_PRERELEASE.search(self.version))

    @property
    def minor(self) -> str:
        major, minor = self.version.split(".")[:2]
        return f"{major}.{re.match(r'\d+', minor).group(0)}"

    @property
    def major(self) -> int:
        return int(self.version.split(".", 1)[0])


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", _PRERELEASE.sub("", version)))


def parse_history(text: str) -> list[Release]:
    releases: list[Release] = []
    current: tuple[str, date] | None = None
    lines: list[str] = []

    def close() -> None:
        if current is None:
            return
        items: list[str] = []
        for line in lines:
            if line.startswith(("* ", "- ")):
                items.append(line[2:].strip())
            elif items and line.startswith((" ", "\t")) and line.strip():
                items[-1] += " " + line.strip()
        releases.append(Release(current[0], current[1], items, "\n".join(lines).strip()))

    for line in text.splitlines():
        if m := _HEADING.match(line):
            close()
            current, lines = (m.group(1), date.fromisoformat(m.group(2))), []
        elif current is not None:
            lines.append(line)
    close()
    return releases


def calendar_from(releases: list[Release], *, tenant: str) -> VersionCalendar:
    stable = [r for r in releases if not r.prerelease]
    labels: dict[str, date] = {r.version: r.date for r in stable}
    by_minor: dict[str, list[Release]] = defaultdict(list)
    by_major: dict[int, list[Release]] = defaultdict(list)
    for r in stable:
        by_minor[r.minor].append(r)
        by_major[r.major].append(r)
    for minor, rs in by_minor.items():
        labels.setdefault(minor, min(rs, key=lambda r: _key(r.version)).date)
    for major, rs in by_major.items():
        labels[f"{major}.x"] = max(rs, key=lambda r: _key(r.version)).date
    return VersionCalendar(tenant, labels)


def series_start(label: str) -> str:
    """The calendar label where a docs version label begins: '2.x' -> '2.0', '1.10' -> '1.10'."""
    return f"{label.split('.', 1)[0]}.0" if label.endswith(".x") else label


def release_doc_id(minor: str) -> str:
    return f"pyd_release_{minor}"


def release_note_documents(releases: list[Release], *, tenant: str, web_url: str, tag: str,
                           history_file: str = "HISTORY.md") -> Iterator[tuple[Document, ParsedDoc]]:
    by_minor: dict[str, list[Release]] = defaultdict(list)
    for r in releases:
        by_minor[r.minor].append(r)
    for minor, rs in sorted(by_minor.items(), key=lambda kv: _key(kv[0]), reverse=True):
        rs = sorted(rs, key=lambda r: r.date, reverse=True)
        title = f"Pydantic {minor} release notes"
        text = f"# {title}\n\n" + "\n\n".join(f"## v{r.version} ({r.date.isoformat()})\n\n{r.body}" for r in rs)
        parsed = parse_markdown(text, title_hint=title)
        stable = [r.date for r in rs if not r.prerelease]
        yield Document(
            doc_id=release_doc_id(minor), tenant=tenant, source="Pydantic", kind=DocKind.release_note,
            title=title, version=minor, issue_date=min(stable or [r.date for r in rs]), refs=[],
            language="en", source_url=f"{web_url.rstrip('/')}/blob/{tag}/{history_file}", fetched_at=None,
            sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(), provenance="official",
            topics=["release_notes"], attrs={"path": history_file, "tag": tag},
        ), parsed


def _page_major(doc: Document) -> int | None:
    m = re.match(r"\d+", doc.version or "")
    return int(m.group(0)) if m else None


def _targets(name: str, pages_by_symbol: dict[str, list[str]]) -> list[str]:
    """Pages naming `name`. A dotted name not written out in full falls back to its last part;
    when the qualifier is a class ("Field.include"), the page must name the class too, since a
    bare attribute name ("include") is common."""
    if name in pages_by_symbol:
        return pages_by_symbol[name]
    if "." not in name:
        return []
    qualifier, last = name.rsplit(".", 1)
    pages = set(pages_by_symbol.get(last, []))
    owner = qualifier.rsplit(".", 1)[-1]
    if owner[:1].isupper():
        pages &= set(pages_by_symbol.get(owner, []))
    return sorted(pages)


def release_edges(releases: list[Release], pages_by_symbol: dict[str, list[str]], *,
                  docs: list[Document]) -> list[RawEdge]:
    majors = {d.doc_id: _page_major(d) for d in docs}
    tenant = docs[0].tenant if docs else ""
    edges: dict[tuple[str, str, str], RawEdge] = {}
    for release in releases:
        if release.prerelease:
            continue
        for item in release.items:
            for pattern, edge_type in ((_REMOVE, EdgeType.removed_in), (_DEPRECATE, EdgeType.deprecated_in)):
                m = pattern.match(item)
                name = symbol(m.group(1)) if m else None
                if not name:
                    continue
                for target in _targets(name, pages_by_symbol):
                    page_major = majors.get(target)
                    if page_major is None or page_major >= release.major:
                        continue  # only pages of an older series
                    source = release_doc_id(release.minor)
                    edges.setdefault((source, target, edge_type), RawEdge(
                        tenant=tenant, source_doc=source, type=edge_type, target_doc=target,
                        effective_date=None, effective_version=release.version, evidence_text=item[:400],
                        method=EdgeMethod.regex, confidence=REGEX_CONFIDENCE))
    return list(edges.values())
