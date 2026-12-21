"""The `versioned-knowledge` MCP server: version-aware answers, documents, timelines and API changes.

The tenant is fixed when the server starts (`--tenant`); no tool takes a tenant argument, so a
model can never ask about another tenant's data. Another tenant's document id is simply not found.

    python -m opspilot.mcp_servers.knowledge_server --tenant <tenant> [--transport stdio|http]
"""

import argparse
import contextvars

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from opspilot.agents.subgraphs.knowledge import KnowledgeDeps, build_knowledge_graph
from opspilot.common.contracts import Document, Edge
from opspilot.common.llm import start_run
from opspilot.knowledge.answer import KnowledgeAnswer
from opspilot.knowledge.asof import AS_OF_ERROR, AsOfError, resolve_as_of
from opspilot.knowledge.version_graph.changes import ApiChange


class SectionView(BaseModel):
    path: list[str]
    anchor: str | None
    text: str


class DocumentView(BaseModel):
    document: Document
    sections: list[SectionView]


def create_knowledge_server(tenant: str, deps: KnowledgeDeps) -> MCPServer:
    server = MCPServer("versioned-knowledge")
    graph = deps.graph_for(tenant)
    known = set(graph.doc_ids())
    knowledge = build_knowledge_graph(deps)

    def _known(doc_id: str) -> str:
        if doc_id not in known:
            raise ToolError(f"document {doc_id!r} not found")
        return doc_id

    @server.tool()
    def ask(question: str, as_of: str | None = None) -> KnowledgeAnswer:
        """Answer a question from the knowledge base as of a date or version (default: latest), with citations."""
        try:
            resolve_as_of(as_of, deps.calendar_for(tenant), earliest=None)
        except AsOfError as exc:
            raise ToolError(f"{AS_OF_ERROR}{exc}") from exc
        # The server's tasks never hold the calling run's tracker (they start with the server), so each call
        # counts its own spend and returns it; the knowledge agent charges it to the run's budget.
        def answer():
            tracker = start_run(deps.settings)
            return tracker, knowledge.invoke({"question": question, "tenant": tenant, "as_of_raw": as_of})
        tracker, state = contextvars.copy_context().run(answer)
        if state.get("error"):
            raise ToolError(state["error"])
        return state["answer"].model_copy(update={"cost_usd": tracker.spent})

    @server.tool()
    def get_document(doc_id: str) -> DocumentView:
        """One document: its metadata, status and validity, and its sections."""
        _known(doc_id)
        chunks = [c for c in (deps.chunks_for(tenant) if deps.chunks_for else []) if c.doc_id == doc_id]
        return DocumentView(document=graph.document(doc_id),
                            sections=[SectionView(path=c.section_path, anchor=c.anchor, text=c.text) for c in chunks])

    @server.tool()
    def get_timeline(doc_id: str) -> list[Edge]:
        """Every version edge touching a document (what superseded, amended or repealed it, and what it changed)."""
        return graph.history(_known(doc_id))

    @server.tool()
    def list_changes(since_version: str | None = None, symbol: str | None = None) -> list[ApiChange]:
        """API changes (renames, removals, deprecations), optionally since a version and/or for one symbol."""
        changes = deps.changes_for(tenant)
        found = changes.lookup(symbol) if symbol else changes.all()
        if since_version:
            keep = {id(c) for c in changes.since(since_version)}
            found = [c for c in found if id(c) in keep]
        return found

    return server


def _shared_embedder(settings):  # pragma: no cover - loads BGE-M3 (~2 GB) once per process
    global _EMBEDDER
    if _EMBEDDER is None:
        from opspilot.knowledge.embed import embedder_from_settings

        _EMBEDDER = embedder_from_settings(settings)
    return _EMBEDDER


_EMBEDDER = None


def deps_from_settings() -> KnowledgeDeps:  # pragma: no cover - needs the built index and model keys
    from functools import cache

    from opspilot.common.config import get_settings
    from opspilot.common.llm import build_model, get_chat_model
    from opspilot.ingest.corpus import TenantStore
    from opspilot.knowledge.qdrant_store import shared_client
    from opspilot.knowledge.rerank import reranker_from_settings
    from opspilot.knowledge.retriever import HybridRetriever
    from opspilot.knowledge.version_graph.changes import ChangeIndex
    from opspilot.knowledge.version_graph.graph import VersionGraph

    settings = get_settings()
    store = cache(lambda t: TenantStore(settings.data_dir, t))
    graph_for = cache(lambda t: VersionGraph.load(store(t).graph_path))
    embedder = _shared_embedder(settings)
    retriever = HybridRetriever(shared_client(settings), embedder, reranker_from_settings(settings, embedder=embedder),
                                candidates=settings.retrieval.candidates)
    return KnowledgeDeps(retriever=retriever, graph_for=graph_for,
                         changes_for=cache(lambda t: ChangeIndex(store(t).load_changes())),
                         calendar_for=lambda t: graph_for(t).calendar,
                         chunks_for=cache(lambda t: store(t).load_chunks()),
                         small=get_chat_model("small", settings=settings),
                         strong=get_chat_model("strong", settings=settings), settings=settings,
                         second=build_model(settings.models.second_opinion, settings)
                         if settings.models.second_opinion else None)


def main(argv: list[str] | None = None) -> None:  # pragma: no cover - process entry point
    parser = argparse.ArgumentParser(description="Run the versioned-knowledge MCP server for one tenant.")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    args = parser.parse_args(argv)
    server = create_knowledge_server(args.tenant, deps_from_settings())
    server.run("stdio" if args.transport == "stdio" else "streamable-http")


if __name__ == "__main__":
    main()
