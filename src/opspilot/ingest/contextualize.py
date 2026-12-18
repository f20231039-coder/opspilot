"""Contextual retrieval: a short, model-written context per chunk, embedded with the chunk.

A chunk often lacks what makes it findable ("this method" / "the entity" without naming them).
One generator call per batch of chunks *of the same document* writes 1-2 sentences per chunk
situating it in its document. Contexts are cached by chunk content (sha256 of header + text), so a
re-run or a re-chunk only asks for new or edited chunks, and a quota stop keeps what was done.

    uv run python -m opspilot.ingest.contextualize --tenant tenant_a
"""

import hashlib
import html
import json
import re
from collections.abc import Callable
from itertools import groupby
from pathlib import Path

from opspilot.common.contracts import Chunk
from opspilot.common.llm import QuotaExhausted

PROMPT = """Document: {title}

Below are numbered chunks from this document. For EACH chunk write one or two sentences of context
that situate it within the document (what it is about, which API, rule or entity it concerns), to help
search find it. Do not repeat the chunk; do not add facts that are not in the document.
Reply with exactly one line per chunk, in the form `N: context`.

{chunks}"""
CHUNK_CHARS = 1500
_LINE = re.compile(r"^\s*\[?(\d+)\]?\s*[:.)\-]\s*(.+)$")


def chunk_key(c: Chunk) -> str:
    return hashlib.sha256(f"{c.header}\n{c.text}".encode()).hexdigest()


class ContextCache:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._data: dict[str, str] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._data[row["key"]] = row["context"]

    def __len__(self) -> int:
        return len(self._data)

    def get(self, c: Chunk) -> str | None:
        return self._data.get(chunk_key(c))

    def put(self, c: Chunk, context: str) -> None:
        key = chunk_key(c)
        if self._data.get(key) == context:
            return
        self._data[key] = context
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"key": key, "chunk_id": c.chunk_id, "context": context}) + "\n")


def parse_contexts(reply: str, n: int) -> dict[int, str]:
    out = {}
    for line in reply.splitlines():
        m = _LINE.match(line)
        if m and 1 <= int(m.group(1)) <= n and int(m.group(1)) not in out:
            out[int(m.group(1))] = m.group(2).strip()
    return out


def _prompt(title: str, chunks: list[Chunk]) -> str:
    body = "\n\n".join(f'<chunk n="{i}" section="{html.escape(" > ".join(c.section_path), quote=True)}">\n'
                       f"{html.escape(c.text[:CHUNK_CHARS], quote=False)}\n</chunk>"
                       for i, c in enumerate(chunks, 1))
    return PROMPT.format(title=title, chunks=body)


def contextualize(chunks: list[Chunk], call: Callable[[str], str], cache: ContextCache, *, batch: int = 10,
                  titles: dict[str, str]) -> dict[str, str]:
    """chunk_id -> context for every chunk that has one (cached or newly written). Stops cleanly on quota."""
    out = {c.chunk_id: cache.get(c) for c in chunks if cache.get(c)}
    todo = [c for c in chunks if c.chunk_id not in out]
    for doc_id, group in groupby(sorted(todo, key=lambda c: c.doc_id), key=lambda c: c.doc_id):
        group = list(group)
        for start in range(0, len(group), batch):
            part = group[start:start + batch]
            try:
                reply = call(_prompt(titles.get(doc_id, doc_id), part))
            except QuotaExhausted:
                return out
            for n, context in parse_contexts(reply, len(part)).items():
                cache.put(part[n - 1], context)
                out[part[n - 1].chunk_id] = context
    return out


def apply_contexts(chunks: list[Chunk], cache: ContextCache) -> list[Chunk]:
    return [c.model_copy(update={"context": cache.get(c)}) if cache.get(c) else c for c in chunks]


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - network job
    import argparse

    from opspilot.common.config import get_settings
    from opspilot.common.generator import free_generator, paid_generator
    from opspilot.ingest.corpus import TenantStore

    ap = argparse.ArgumentParser(description="Write model contexts for a tenant's chunks (resumable).")
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--paid", action="store_true", help="use the Bedrock fallback model (capped $0.50 per run)")
    args = ap.parse_args(argv)
    store = TenantStore(get_settings().data_dir, args.tenant)
    chunks = store.load_chunks()
    titles = {d.doc_id: d.title for d in store.load_documents()}
    cache = ContextCache(store.root / "chunk_contexts.jsonl")
    got = contextualize(chunks, paid_generator() if args.paid else free_generator(), cache, titles=titles, batch=20)
    print(f"{len(got)}/{len(chunks)} chunks have a context"
          + ("" if len(got) == len(chunks) else " (stopped early: re-run later to continue)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
