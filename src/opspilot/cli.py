"""Command-line entry point. Makefile targets are thin shims over these commands."""

import json
from collections import Counter

import typer

from opspilot.common.config import get_settings
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.pipeline import STEP_ORDER, AdapterUnavailable, StepUnavailable, run_ingest
from opspilot.ingest.polite_session import MissingContact
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.tenancy.context import UnknownTenant, get_tenant, load_tenants

app = typer.Typer(no_args_is_help=True, help="OpsPilot pipeline commands.")
TENANT = typer.Option(..., "--tenant", help="Tenant id from configs/tenants.yaml, e.g. tenant_b.")


def _run(tenant: str, steps: set[str], refresh: bool) -> None:
    try:
        report = run_ingest(tenant, steps=steps, refresh=refresh, refresh_index=True)
    except (UnknownTenant, AdapterUnavailable, StepUnavailable, MissingContact) as e:
        typer.echo(str(e))
        raise typer.Exit(2) from e
    except ValueError as e:
        typer.echo(str(e))
        raise typer.Exit(2) from e
    typer.echo(f"{tenant}: steps {', '.join(report.steps)}")
    if "fetch" in report.steps:
        typer.echo(f"  fetched {report.fetched}, skipped {report.skipped}, failed {len(report.fetch_failures)}")
        for url, reason in report.fetch_failures:
            typer.echo(f"    FAILED {url}: {reason}")
    if "parse" in report.steps:
        typer.echo(f"  documents {report.documents}, parse failures {len(report.parse_failures)}")
    if "graph" in report.steps:
        typer.echo(f"  edges {report.edges}, unresolved targets {report.unresolved}")
    if "chunk" in report.steps:
        typer.echo(f"  chunks {report.chunks}")
    if report.revalidated:
        typer.echo(f"  index validity refreshed for {report.revalidated} documents")
    if "index" in report.steps:
        typer.echo(f"  indexed {report.indexed}")


@app.command()
def fetch(tenant: str = TENANT,
          refresh: bool = typer.Option(False, help="Re-fetch live pages to catch in-place updates.")) -> None:
    """Download the tenant's sources (polite, resumable)."""
    _run(tenant, {"fetch"}, refresh)


@app.command()
def ingest(tenant: str = TENANT,
           steps: str = typer.Option("fetch,parse,graph,chunk", help=f"Comma-separated: {','.join(STEP_ORDER)}"),
           refresh: bool = typer.Option(False, help="Re-fetch live pages during the fetch step.")) -> None:
    """Run ingest steps for one tenant (always in pipeline order)."""
    _run(tenant, {s.strip() for s in steps.split(",") if s.strip()}, refresh)


@app.command()
def stats(tenant: str = TENANT) -> None:
    """Print and save corpus statistics (data/<tenant>/stats.json)."""
    try:
        get_tenant(load_tenants(), tenant)
    except UnknownTenant as e:
        typer.echo(str(e))
        raise typer.Exit(2) from e
    store = TenantStore(get_settings().data_dir, tenant)
    docs = store.load_documents()
    failures_path = store.root / "parse_failures.json"
    failures = json.loads(failures_path.read_text(encoding="utf-8")) if failures_path.exists() else []
    graph = VersionGraph.load(store.graph_path) if store.graph_path.exists() else None
    result = {
        "tenant": tenant,
        "documents": len(docs),
        "docs_by_source": Counter(d.source for d in docs),
        "docs_by_kind": Counter(str(d.kind) for d in docs),
        "docs_by_topic": Counter(t for d in docs for t in d.topics),
        "older_versions": sum("@" in d.doc_id for d in docs),
        "metadata_only": sum(d.provenance == "metadata_only" for d in docs),
        "edges": graph.edge_count() if graph else 0,
        "unresolved_targets": len(graph.unresolved()) if graph else 0,
        "chunks": len(store.load_chunks()),
        "parse_failures": failures,
    }
    store.root.mkdir(parents=True, exist_ok=True)
    (store.root / "stats.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    typer.echo(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    app()
