"""RBI crawler: payments Master Directions (with previous versions) and named circulars.

Only HTML pages on www.rbi.org.in are fetched. PDFs on rbidocs.rbi.org.in sit behind a
bot-protection challenge, which this crawler does not try to get around; the HTML pages
carry the same text (DATA.md prefers HTML where available).
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from opspilot.ingest.adapters.rbi_slice.ref_number import extract_ref_numbers
from opspilot.ingest.listing import CrawlReport, Listing
from opspilot.ingest.manifest import FetchRecord, Manifest
from opspilot.ingest.polite_session import HostNotAllowed, PoliteSession, RobotsDisallowed

SAVE_EVERY = 5  # manifest checkpoint interval (fetches)

TENANT = "tenant_b"  # wired from tenants.yaml when the adapter is built (Phase F, F7)
ADAPTER = "rbi_slice"


@dataclass(frozen=True)
class CircularPage:
    title: str
    text: str
    body_html: str
    pdf_url: str | None
    ref_hint: str | None
    previous_versions_url: str | None


def decode_html(content: bytes) -> str:
    """RBI pages are mostly UTF-8, some older ones Windows-1252."""
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_md_listing(html: str, base_url: str) -> list[Listing]:
    """Master Directions listing: date header rows followed by one row per direction."""
    items: list[Listing] = []
    current: date | None = None
    for row in HTMLParser(html).css("tr"):
        header = row.css_first("td.tableheader b")
        if header is not None:
            try:
                current = datetime.strptime(_clean(header.text()), "%b %d, %Y").date()
            except ValueError:
                pass
            continue
        link = row.css_first("a.link2")
        if link is not None and link.attributes.get("href"):
            items.append(Listing(
                url=urljoin(base_url, link.attributes["href"]),
                title=_clean(link.text()),
                listed_date=current,
                source_page=base_url,
            ))
    return items


def parse_circular_page(html: str, base_url: str) -> CircularPage:
    """A circular or Master Direction detail page."""
    tree = HTMLParser(html)
    # Detail pages nest one tablebg table directly inside another; the HTML parser closes
    # the outer one empty, so take the one that actually holds the text.
    tables = tree.css("table.tablebg")
    if not tables:
        raise ValueError("no document table on page")
    table = max(tables, key=lambda t: len(t.text(strip=True)))
    title_node = table.css_first("td.tableheader b")
    pdf = table.css_first("a[id^=APDF_]")
    text = table.text(separator="\n")
    refs = extract_ref_numbers(text[:2000])
    serial = next((r.normalized for r in refs if r.kind == "rbi_serial"), None)
    prev = next((a for a in tree.css("a") if "Previous Versions" in a.text()), None)
    return CircularPage(
        title=_clean(title_node.text()) if title_node else "",
        text=text,
        body_html=table.html or "",
        pdf_url=urljoin(base_url, pdf.attributes["href"]) if pdf is not None else None,
        ref_hint=serial or (refs[0].normalized if refs else None),
        previous_versions_url=urljoin(base_url, prev.attributes["href"]) if prev else None,
    )


def parse_previous_versions(html: str, base_url: str) -> list[tuple[str, str]]:
    """(label, url) for each archived version of a Master Direction."""
    return [
        (_clean(a.text()), urljoin(base_url, a.attributes["href"]))
        for a in HTMLParser(html).css("a.link1")
        if "NotificationPreVersion" in (a.attributes.get("href") or "")
    ]


def topic_of(title: str, topics: dict[str, list[str]]) -> list[str]:
    lowered = title.lower()
    return [
        topic for topic, keywords in topics.items()
        if any(re.search(rf"\b{re.escape(k.lower())}s?\b", lowered) for k in keywords)
    ]


def crawl_rbi(
    session: PoliteSession, manifest: Manifest, sources: dict, *, raw_dir: Path,
    refresh: bool = False,
) -> CrawlReport:
    """Fetch every payments Master Direction (+ previous versions) and the must-have circulars.

    Resumable: URLs already in the manifest are skipped. With refresh=True the live pages
    (not archived versions, which never change) are fetched again; changed content becomes a
    new manifest row, so the old version is kept.
    """
    report = CrawlReport()
    allowed = set(sources["allowed_hosts"])
    md = sources["master_directions"]
    listing_url = f"{md['url']}?{urlencode({'did': md['did']})}"

    targets: list[tuple[str, str, str | None]] = []  # (url, title hint, version label)
    try:
        resp = session.get(listing_url, allowed_hosts=allowed)
        targets += [(i.url, i.title, None)
                    for i in parse_md_listing(decode_html(resp.content), listing_url)]
    except (httpx.HTTPError, RobotsDisallowed, HostNotAllowed) as e:
        report.failed.append((listing_url, str(e)))
    targets += [(url, ref, None) for ref, url in sources.get("must_have", {}).items()]

    queue = list(targets)
    seen: set[str] = set()
    try:
        while queue:
            url, hint, version_label = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            if urlsplit(url).hostname not in allowed:
                report.failed.append((url, "host not allowed"))
                continue
            known = manifest.latest(url)
            if known is not None and not (refresh and version_label is None):
                report.skipped += 1
                # A previous run may have stored the page but failed on its version list.
                stored_path = raw_dir.parent / known.local_path
                if version_label is None and stored_path.exists():
                    stored = parse_circular_page(decode_html(stored_path.read_bytes()), url)
                    queue += _versions(session, stored, allowed, report)
                continue
            try:
                resp = session.get(url, allowed_hosts=allowed)
                page = parse_circular_page(decode_html(resp.content), url)
            except (httpx.HTTPError, RobotsDisallowed, HostNotAllowed, ValueError) as e:
                report.failed.append((url, str(e)))
                continue
            if not _store(manifest, raw_dir, url, resp, page.title or hint, listing_url,
                          version_label):
                report.skipped += 1  # refreshed, unchanged
            else:
                report.fetched += 1
            if report.fetched % SAVE_EVERY == 0:
                manifest.save()
            if version_label is None:
                queue += _versions(session, page, allowed, report)
    finally:
        manifest.save()  # keep every completed fetch, even if the run is interrupted
    return report


def _versions(session: PoliteSession, page: CircularPage, allowed: set[str],
              report: CrawlReport) -> list[tuple[str, str, str | None]]:
    if not page.previous_versions_url:
        return []
    try:
        resp = session.get(page.previous_versions_url, allowed_hosts=allowed)
    except (httpx.HTTPError, RobotsDisallowed, HostNotAllowed) as e:
        report.failed.append((page.previous_versions_url, str(e)))
        return []
    versions = parse_previous_versions(decode_html(resp.content), page.previous_versions_url)
    return [(v_url, label, label) for label, v_url in versions]


def _store(manifest: Manifest, raw_dir: Path, url: str, resp: httpx.Response,
           title: str, source_page: str, version_label: str | None = None) -> bool:
    sha = hashlib.sha256(resp.content).hexdigest()
    path = raw_dir / "RBI" / f"{sha[:16]}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)
    return manifest.add(FetchRecord(
        url=url,
        final_url=str(resp.url),
        fetched_at=datetime.now(UTC),
        sha256=sha,
        content_type=resp.headers.get("content-type", "text/html"),
        local_path=path.relative_to(raw_dir.parent).as_posix(),  # portable: relative to data dir
        tenant=TENANT,
        adapter=ADAPTER,
        source_page=source_page,
        provenance="official",
        http_status=resp.status_code,
        title=title,
        version_label=version_label,
    ))
