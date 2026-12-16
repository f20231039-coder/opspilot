"""The golden set: questions with gold answers and gold documents, one JSON object per line.

Lines starting with `//` are comments (the file opens with "AI-drafted from official sources").
"""

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

Category = Literal["factual", "as_of", "timeline", "multi_hop", "trap", "out_of_scope"]
DEFAULT_TENANTS = frozenset({"tenant_a", "tenant_b"})


class GoldenSetError(ValueError):
    pass


class GoldenItem(BaseModel):
    id: str
    tenant: str
    question: str
    as_of: str | None
    gold_answer: str
    gold_doc_ids: list[str]
    gold_versions: list[str]
    category: Category
    notes: str = ""


def load_golden(path: Path, *, tenants: set[str] | frozenset[str] = DEFAULT_TENANTS) -> list[GoldenItem]:
    items: list[GoldenItem] = []
    seen: set[str] = set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            raw = json.loads(line)
            item = GoldenItem.model_validate(raw)
        except (json.JSONDecodeError, ValidationError) as e:
            ident = raw.get("id", f"line {n}") if isinstance(locals().get("raw"), dict) else f"line {n}"
            raise GoldenSetError(f"{ident}: {e}") from None
        if item.id in seen:
            raise GoldenSetError(f"duplicate id {item.id}")
        if item.tenant not in tenants:
            raise GoldenSetError(f"{item.id}: unknown tenant {item.tenant}")
        if item.category != "out_of_scope" and not item.gold_doc_ids:
            raise GoldenSetError(f"{item.id}: a {item.category} item needs gold_doc_ids")
        seen.add(item.id)
        items.append(item)
    return items


def freeze(path: Path, record: Path) -> str:
    """Record the set's sha256 the first time; afterwards refuse a set that changed since."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if record.exists():
        frozen = record.read_text(encoding="utf-8").split()[0]
        if frozen != digest:
            raise GoldenSetError(f"{path} changed since it was frozen ({frozen[:12]}…); "
                                 "results would not be comparable — restore it or start a new results set")
        return digest
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(f"{digest}  {Path(path).name}\n", encoding="utf-8")
    return digest
