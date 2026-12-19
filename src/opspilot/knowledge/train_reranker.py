"""Fine-tune a small cross-encoder reranker on this corpus, on CPU.

1. Synthetic questions: a generator model reads ~10 chunks per call and writes one question per chunk
   (answerable from that chunk alone), cached to JSONL so the job resumes after a quota stop.
2. Leakage filter: questions that match an evaluation question (same normalised text, or embedding
   cosine >= threshold) are dropped, so the tuned model never sees the test set.
3. Hard negatives: the hybrid retriever's candidates for the question, minus the source chunk and
   other chunks of the same document section (likely to answer it too).
4. Train MiniLM-L6 with binary cross-entropy for 1-2 epochs; the model is saved under data/models/.
"""

import html
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from opspilot.common.contracts import Chunk
from opspilot.knowledge.retriever import SearchResult

PROMPT = """Below are numbered passages from documentation and regulations.
For EACH passage write ONE question a user might ask that the passage answers on its own.
Write the question the way a user would ask it (no "according to the passage"), specific enough that this
passage is the best answer. If a passage has no answerable content (a table of contents, a heading only,
boilerplate), write NONE for it.
Reply with exactly one line per passage, in the form `N: question`.

{passages}"""

_LINE = re.compile(r"^\s*\[?(\d+)\]?\s*[:.)\-]\s*(.*)$")
_SPACE = re.compile(r"\s+")
PASSAGE_CHARS = 1200


@dataclass(frozen=True)
class SynthQuery:
    chunk_id: str
    doc_id: str
    question: str


def passage_text(c: Chunk) -> str:
    return f"{c.header}\n{c.text}"


def batch_prompt(chunks: Sequence[Chunk]) -> str:
    parts = [f"[{i}]\n{html.escape(passage_text(c)[:PASSAGE_CHARS], quote=False)}" for i, c in enumerate(chunks, 1)]
    return PROMPT.format(passages="\n\n".join(parts))


def parse_questions(reply: str, chunks: Sequence[Chunk]) -> list[SynthQuery]:
    out, seen = [], set()
    for line in reply.splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        n, question = int(m.group(1)), m.group(2).strip().strip("`\"")
        if not (1 <= n <= len(chunks)) or n in seen or not question or question.upper().startswith("NONE"):
            continue
        seen.add(n)
        c = chunks[n - 1]
        out.append(SynthQuery(c.chunk_id, c.doc_id, question))
    return out


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text).strip().casefold()


def _cos(a: Sequence[float], b: Sequence[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb) if na and nb else 0.0


def drop_leaks(queries: list[SynthQuery], protected: list[str], *, embed: Callable[[list[str]], list[list[float]]],
               threshold: float = 0.9) -> list[SynthQuery]:
    """Queries that are not near-duplicates of any protected (evaluation) question."""
    banned = {_norm(p) for p in protected}
    candidates = [q for q in queries if _norm(q.question) not in banned]
    if not candidates or not protected:
        return candidates
    pvecs = embed([_norm(p) for p in protected])
    qvecs = embed([_norm(q.question) for q in candidates])
    return [q for q, v in zip(candidates, qvecs, strict=True) if max(_cos(v, p) for p in pvecs) < threshold]


def split_by_corpus(queries: list[SynthQuery], chunk_ids: set[str]) -> tuple[list[SynthQuery], list[SynthQuery]]:
    """Questions whose source chunk is in the current corpus, and those whose chunk left it (e.g. written before
    a rejected ingest change was rolled back): the latter have no positive passage to train on."""
    kept = [q for q in queries if q.chunk_id in chunk_ids]
    return kept, [q for q in queries if q.chunk_id not in chunk_ids]


def mine_negatives(source: Chunk, hits: list[SearchResult], *, k: int = 3) -> list[Chunk]:
    """The highest-ranked candidates that are neither the source chunk nor in its document section."""
    out = []
    for h in hits:
        c = h.chunk
        if c.chunk_id == source.chunk_id or (c.doc_id == source.doc_id and c.section_path == source.section_path):
            continue
        out.append(c)
        if len(out) == k:
            break
    return out


def training_rows(examples: list[tuple[SynthQuery, Chunk, list[Chunk]]]) -> list[tuple[str, str, float]]:
    rows = []
    for q, positive, negatives in examples:
        rows.append((q.question, passage_text(positive), 1.0))
        rows.extend((q.question, passage_text(n), 0.0) for n in negatives)
    return rows


def train(rows: list[tuple[str, str, float]], *, base_model: str, out_dir: Path, epochs: int = 1,
          batch_size: int = 16, max_length: int = 256, max_steps: int = -1, model_dir: Path | None = None,
          seed: int = 0) -> Path:  # pragma: no cover - exercised by the slow test and the CPU job
    from datasets import Dataset
    from sentence_transformers.cross_encoder import (
        CrossEncoder,
        CrossEncoderTrainer,
        CrossEncoderTrainingArguments,
    )
    from sentence_transformers.cross_encoder.losses import BinaryCrossEntropyLoss

    model = CrossEncoder(base_model, device="cpu", max_length=max_length,
                         cache_folder=str(model_dir) if model_dir else None)
    data = Dataset.from_dict({"query": [r[0] for r in rows], "passage": [r[1] for r in rows],
                              "label": [r[2] for r in rows]}).shuffle(seed=seed)
    args = CrossEncoderTrainingArguments(
        output_dir=str(Path(out_dir) / "checkpoints"), per_device_train_batch_size=batch_size,
        num_train_epochs=epochs, max_steps=max_steps, learning_rate=2e-5, warmup_steps=max(1, len(rows) // batch_size // 10),
        seed=seed, save_strategy="no", logging_steps=50, report_to=[], use_cpu=True, dataloader_num_workers=0)
    trainer = CrossEncoderTrainer(model=model, args=args, train_dataset=data, loss=BinaryCrossEntropyLoss(model))
    trainer.train()
    out = Path(out_dir)
    model.save_pretrained(str(out))
    return out
