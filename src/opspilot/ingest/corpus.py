"""On-disk store for one tenant's corpus.

    data/<tenant>/
        raw/<adapter>/...        downloaded source files
        manifest.parquet         one row per fetched (url, sha256)
        documents.parquet        Document metadata
        parsed/<doc_id>.json     parsed blocks
        graph.json               version graph
        api_changes.json         API changes between versions
        chunks.parquet           chunks for the index

Tenants never share a file. Paths stored in the manifest are relative to the tenant root.
"""

from dataclasses import dataclass
from pathlib import Path

import polars as pl

from opspilot.common.contracts import Chunk, Document
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.changes import ApiChange


@dataclass(frozen=True)
class TenantStore:
    data_dir: Path
    tenant: str

    @property
    def root(self) -> Path:
        return Path(self.data_dir) / self.tenant

    def raw_dir(self, adapter: str) -> Path:
        return self.root / "raw" / adapter

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.parquet"

    @property
    def documents_path(self) -> Path:
        return self.root / "documents.parquet"

    @property
    def graph_path(self) -> Path:
        return self.root / "graph.json"

    @property
    def changes_path(self) -> Path:
        return self.root / "api_changes.json"

    def save_changes(self, changes: list[ApiChange]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.changes_path.write_text("[" + ",".join(c.model_dump_json() for c in changes) + "]", encoding="utf-8")

    def load_changes(self) -> list[ApiChange]:
        if not self.changes_path.exists():
            return []
        import json

        return [ApiChange.model_validate(c) for c in json.loads(self.changes_path.read_text(encoding="utf-8"))]

    @property
    def chunks_path(self) -> Path:
        return self.root / "chunks.parquet"

    @property
    def parsed_dir(self) -> Path:
        return self.root / "parsed"

    def resolve(self, local_path: str) -> Path:
        """A manifest `local_path` (relative, POSIX) as an absolute path."""
        return self.root / local_path

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def save_documents(self, docs: list[Document]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        rows = [{"json": d.model_dump_json()} for d in docs]
        pl.DataFrame(rows, schema={"json": pl.Utf8}).write_parquet(self.documents_path)

    def load_documents(self) -> list[Document]:
        if not self.documents_path.exists():
            return []
        return [Document.model_validate_json(j) for j in pl.read_parquet(self.documents_path)["json"]]

    def _parsed_path(self, doc_id: str) -> Path:
        return self.parsed_dir / f"{doc_id.replace('@', '__')}.json"

    def save_parsed(self, doc_id: str, doc: ParsedDoc) -> None:
        path = self._parsed_path(doc_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(doc.model_dump_json(), encoding="utf-8")

    def load_parsed(self, doc_id: str) -> ParsedDoc:
        return ParsedDoc.model_validate_json(self._parsed_path(doc_id).read_text(encoding="utf-8"))

    def save_chunks(self, chunks: list[Chunk]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        rows = [{"json": c.model_dump_json()} for c in chunks]
        pl.DataFrame(rows, schema={"json": pl.Utf8}).write_parquet(self.chunks_path)

    def load_chunks(self) -> list[Chunk]:
        if not self.chunks_path.exists():
            return []
        return [Chunk.model_validate_json(j) for j in pl.read_parquet(self.chunks_path)["json"]]
