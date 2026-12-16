"""On-disk corpus store: data/metadata.parquet and data/parsed/<doc_id>.json."""

from pathlib import Path

import polars as pl

from opspilot.common.config import get_settings
from opspilot.common.contracts import Document
from opspilot.ingest.parse.blocks import ParsedDoc


def _dir(data_dir: Path | None) -> Path:
    return Path(data_dir) if data_dir is not None else get_settings().data_dir


def save_metas(metas: list[Document], *, data_dir: Path | None = None) -> None:
    path = _dir(data_dir) / "metadata.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"json": m.model_dump_json()} for m in metas]
    pl.DataFrame(rows, schema={"json": pl.Utf8}).write_parquet(path)


def load_metas(*, data_dir: Path | None = None) -> list[Document]:
    path = _dir(data_dir) / "metadata.parquet"
    if not path.exists():
        return []
    return [Document.model_validate_json(j) for j in pl.read_parquet(path)["json"]]


def _parsed_path(doc_id: str, data_dir: Path | None) -> Path:
    safe = doc_id.replace("@", "__")
    return _dir(data_dir) / "parsed" / f"{safe}.json"


def save_parsed(doc_id: str, doc: ParsedDoc, *, data_dir: Path | None = None) -> None:
    path = _parsed_path(doc_id, data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc.model_dump_json(), encoding="utf-8")


def load_parsed(doc_id: str, *, data_dir: Path | None = None) -> ParsedDoc:
    return ParsedDoc.model_validate_json(_parsed_path(doc_id, data_dir).read_text(encoding="utf-8"))
