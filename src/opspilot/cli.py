"""Command-line entry point. Makefile targets are thin shims over these commands."""

import json
from collections import Counter
from pathlib import Path

import typer
import yaml

from opspilot.common.config import CrawlerSettings, get_settings
from opspilot.ingest.adapters.rbi_slice.crawler import crawl_rbi, topic_of
from opspilot.ingest.adapters.rbi_slice.metadata import dedupe, extract_metadata
from opspilot.ingest.corpus import load_metas, save_metas, save_parsed
from opspilot.ingest.manifest import Manifest
from opspilot.ingest.polite_session import MissingContact, PoliteSession

app = typer.Typer(no_args_is_help=True, help="OpsPilot pipeline commands.")
SOURCES_FILE = Path("configs/sources.yaml")


def load_sources() -> dict:
    return yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8"))


def make_session(settings: CrawlerSettings) -> PoliteSession:
    return PoliteSession(settings)


def _data_dir() -> Path:
    return get_settings().data_dir


@app.command()
def crawl(
    issuer: str = typer.Option("rbi", help="rbi (npci is disabled, see message)"),
    refresh: bool = typer.Option(False, help="Re-fetch live pages to catch in-place updates."),
) -> None:
    """Download in-scope RBI documents (polite, resumable)."""
    if issuer.lower() != "rbi":
        typer.echo(
            "NPCI crawling is disabled: npci.org.in/robots.txt disallows all crawlers except a "
            "named list. Download NPCI circulars manually in a browser instead."
        )
        raise typer.Exit(1)
    try:
        session = make_session(get_settings().crawler)
    except MissingContact as e:
        typer.echo(str(e))
        raise typer.Exit(2) from e
    data = _data_dir()
    manifest = Manifest(data / "manifest.parquet")
    report = crawl_rbi(session, manifest, load_sources()["rbi"], raw_dir=data / "raw",
                       refresh=refresh)
    typer.echo(f"fetched {report.fetched}, skipped {report.skipped}, failed {len(report.failed)}")
    for url, reason in report.failed:
        typer.echo(f"  FAILED {url}: {reason}")


@app.command()
def parse() -> None:
    """Parse every downloaded document, extract metadata, write data/metadata.parquet."""
    from opspilot.ingest.parse.docling_parser import parse_file, release_models

    data = _data_dir()
    topics = load_sources()["rbi"]["topics"]
    manifest = Manifest(data / "manifest.parquet")
    parsed_by_sha, metas, failures = {}, [], []
    try:
        for rec in manifest.records():
            try:
                doc = parse_file(data / rec.local_path)
            except FileNotFoundError:
                failures.append({"url": rec.url, "title": rec.title, "reason": "missing_raw"})
                continue
            except Exception as e:  # noqa: BLE001 - one bad file must not stop the run
                failures.append({"url": rec.url, "title": rec.title,
                                 "reason": f"parse_error:{type(e).__name__}"})
                continue
            if not doc.ok:
                failures.append({"url": rec.url, "title": rec.title, "reason": doc.failure_reason})
                continue
            parsed_by_sha[rec.sha256] = doc
            metas.append(extract_metadata(doc, rec, topic_of(rec.title, topics)))
    finally:
        release_models()
    metas = dedupe(metas)
    for meta in metas:
        save_parsed(meta.doc_id, parsed_by_sha[meta.sha256], data_dir=data)
    save_metas(metas, data_dir=data)
    (data / "parse_failures.json").write_text(json.dumps(failures, indent=2), encoding="utf-8")
    typer.echo(f"parsed {len(metas)} documents, {len(failures)} failures")


@app.command()
def stats() -> None:
    """Print and save corpus statistics (data/stats.json)."""
    data = _data_dir()
    metas = load_metas(data_dir=data)
    failures_path = data / "parse_failures.json"
    failures = json.loads(failures_path.read_text(encoding="utf-8")) if failures_path.exists() else []
    refs = {r for m in metas for r in m.ref_numbers}
    result = {
        "documents": len(metas),
        "docs_by_issuer": Counter(str(m.issuer) for m in metas),
        "docs_by_type": Counter(str(m.doc_type) for m in metas),
        "docs_by_topic": Counter(t for m in metas for t in m.topics),
        "older_versions": sum("@" in m.doc_id for m in metas),
        "metadata_only": sum(m.provenance == "metadata_only" for m in metas),
        "parse_failures": failures,
        "missing_must_have": [r for r in load_sources()["rbi"].get("must_have", {}) if r not in refs],
    }
    (data / "stats.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    typer.echo(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    app()
