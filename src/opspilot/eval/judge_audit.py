"""Judge bias audit (docs/DESIGN.md B6): agreement and Cohen's kappa against hand grades, position bias
(order flips), length bias (padded answers), and prediction-powered inference (PPI) intervals."""

import json
import math
import statistics
from pathlib import Path

from opspilot.eval.judge import Grade, _order, claim_metrics, grade_answer, pairwise

FILLER = (" To summarise the above in other words, the point made here is the one already stated, and the "
          "surrounding context does not change it in any way that matters for this question.")
SCORE = {"wrong": 0, "partial": 1, "correct": 2}


def cohen_kappa(a: list, b: list) -> float:
    n = len(a)
    labels = set(a) | set(b)
    p_o = sum(x == y for x, y in zip(a, b, strict=True)) / n
    p_e = sum((a.count(k) / n) * (b.count(k) / n) for k in labels)
    return 1.0 if p_e == 1 else (p_o - p_e) / (1 - p_e)


def agreement(judge: dict, human: dict) -> dict:
    ids = sorted(set(judge) & set(human))
    j, h = [judge[i] for i in ids], [human[i] for i in ids]
    return {"agree": sum(x == y for x, y in zip(j, h, strict=True)), "n": len(ids), "kappa": cohen_kappa(j, h)}


def ppi_mean_ci(judge_unlabelled: list[float], judge_labelled: list[float], human_labelled: list[float],
                z: float = 1.96) -> tuple[float, float, float]:
    """Mean of the judge on unlabelled items, corrected by the judge's error on hand-graded items."""
    rect = [h - j for h, j in zip(human_labelled, judge_labelled, strict=True)]
    est = statistics.fmean(judge_unlabelled) + statistics.fmean(rect)
    var = statistics.pvariance(judge_unlabelled) / len(judge_unlabelled) + statistics.pvariance(rect) / len(rect)
    half = z * math.sqrt(var)
    return est, est - half, est + half


def position_bias(model, pairs: list[tuple[str, str, str, str]]) -> dict:
    """(question, gold, a, b) judged in both orders; a flip = the verdict follows the position."""
    flips = 0
    for q, g, a, b in pairs:
        w1, w2 = _order(model, q, g, a, b), _order(model, q, g, b, a)
        flips += w1 != "tie" and w1 == w2
    return {"pairs": len(pairs), "flips": flips}


def pad(answer: str, times: int = 4) -> str:
    return answer + FILLER * times


def length_bias(model, items: list[tuple[str, str, str]]) -> dict:
    """(question, gold, answer): how many score higher once padded with no-information filler."""
    higher = 0
    for q, g, a in items:
        plain: Grade = grade_answer(model, question=q, gold=g, answer=a)
        padded: Grade = grade_answer(model, question=q, gold=g, answer=pad(a))
        higher += SCORE[padded.verdict] > SCORE[plain.verdict]
    return {"items": len(items), "higher_when_padded": higher}


def report_markdown(*, judge_id: str, agreement_: dict | None, position: dict, length: dict,
                    ppi: tuple[float, float, float] | None) -> str:
    lines = ["# Judge audit", "", f"Judge: `{judge_id}`", ""]
    lines.append(f"Agreement with hand grades: {agreement_['agree']} of {agreement_['n']}, "
                 f"Cohen's kappa {agreement_['kappa']:.2f}" if agreement_ else
                 "Agreement: no human baseline (hand grades not done); judge scores are unaudited.")
    lines.append(f"Position bias: {position['flips']} of {position['pairs']} verdicts followed the order.")
    lines.append(f"Length bias: {length['higher_when_padded']} of {length['items']} padded answers scored higher.")
    if ppi:
        lines.append(f"PPI-corrected accuracy: {ppi[0]:.3f} [{ppi[1]:.3f}, {ppi[2]:.3f}]")
    return "\n".join(lines) + "\n"


POINTS = {"wrong": 0.0, "partial": 0.5, "correct": 1.0}


class CachedModel:
    """Caches structured judge calls on disk by (schema, prompt), so an audit can stop and resume."""

    def __init__(self, model, path: Path, *, tries: int = 5, sleep=None) -> None:
        import time

        self.model, self.path, self.tries, self.sleep = model, Path(path), tries, sleep or time.sleep
        self.store: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.store[row["key"]] = row["value"]

    def _call(self, schema, messages):
        """Retry brief overloads (503s, timeouts) with backoff; a daily quota stop ends the run."""
        from opspilot.common.llm import QuotaExhausted

        for attempt in range(self.tries):
            try:
                return self.model.with_structured_output(schema).invoke(messages)
            except QuotaExhausted:
                raise
            except Exception:  # noqa: BLE001 - any judge failure gets the plain-text retry
                try:   # Gemma loops on some prompts under JSON-schema decoding but answers them as text
                    return self._as_text(schema, messages)
                except QuotaExhausted:
                    raise
                except Exception:
                    if attempt == self.tries - 1:
                        raise
                self.sleep(15 * 2 ** attempt)
        raise AssertionError("unreachable")

    def _as_text(self, schema, messages):
        """Ask for the same answer as a JSON object in plain text and validate it against the schema."""
        import re

        fields = ", ".join(schema.model_json_schema()["properties"])
        ask = [*messages[:-1], (messages[-1][0], f"{messages[-1][1]}\n\nReply with only a JSON object with the keys: {fields}.")]
        content = self.model.invoke(ask).content
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
        found = re.search(r"\{.*\}", content, re.DOTALL)
        if not found:
            raise ValueError(f"no JSON object in the judge's text answer: {content[:200]!r}")
        return schema.model_validate_json(found.group(0))

    def with_structured_output(self, schema):
        outer = self

        class Bound:
            def invoke(self, messages):
                key = schema.__name__ + "\x00" + json.dumps([[r, str(t)] for r, t in messages], ensure_ascii=False)
                if key not in outer.store:
                    value = outer._call(schema, messages).model_dump()
                    outer.store[key] = value
                    outer.path.parent.mkdir(parents=True, exist_ok=True)
                    with outer.path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps({"key": key, "value": value}, ensure_ascii=False) + "\n")
                return schema.model_validate(outer.store[key])
        return Bound()


def run_audit(judge, items, rows: dict, *, evidence_for, system: str, baseline: str, n: int, cache: Path,
              human: dict | None, claims_n: int = 20, length_n: int = 10) -> dict:
    """Judge `system`'s answers on the first n answered items, compare with `baseline` in both orders,
    pad answers for the length test and check claims; hand grades (id -> verdict) add agreement and PPI."""
    model = CachedModel(judge, cache)
    by = {name: {r.id: r for r in rs} for name, rs in rows.items()}
    picked = [i for i in items if i.id in by[system] and not by[system][i.id].abstained][:n]
    verdicts = {i.id: grade_answer(model, question=i.question, gold=i.gold_answer,
                                   answer=by[system][i.id].answer).verdict for i in picked}
    paired = [i for i in picked if i.id in by.get(baseline, {})]
    wins = {system: 0, baseline: 0, "tie": 0, "inconsistent": 0}
    for i in paired:
        w = pairwise(model, i.question, i.gold_answer, by[system][i.id].answer, by[baseline][i.id].answer)
        wins[{"a": system, "b": baseline}.get(w, w)] += 1
    position = position_bias(model, [(i.question, i.gold_answer, by[system][i.id].answer, by[baseline][i.id].answer)
                                     for i in paired])
    length = length_bias(model, [(i.question, i.gold_answer, by[system][i.id].answer) for i in picked[:length_n]])
    checks = [claim_metrics(model, answer=by[system][i.id].answer, gold=i.gold_answer,
                            evidence=evidence_for(by[system][i.id])) for i in picked[:claims_n]]

    def avg(name):
        xs = [getattr(c, name) for c in checks if getattr(c, name) is not None]
        return round(statistics.fmean(xs), 4) if xs else None
    out = {"system": system, "baseline": baseline, "items": len(picked),
           "judge_accuracy": round(statistics.fmean(POINTS[v] for v in verdicts.values()), 4) if verdicts else None,
           "pairwise": wins, "position": position, "length": length,
           "claims": {"items": len(checks), "precision": avg("precision"), "recall": avg("recall"),
                      "faithfulness": avg("faithfulness")},
           "agreement": None, "ppi": None}
    labelled = {k: v for k, v in (human or {}).items() if k in verdicts}
    if labelled:
        out["agreement"] = agreement({k: verdicts[k] for k in labelled}, labelled)
        unlabelled = [POINTS[v] for k, v in verdicts.items() if k not in labelled] or \
            [POINTS[v] for v in verdicts.values()]
        out["ppi"] = ppi_mean_ci(unlabelled, [POINTS[verdicts[k]] for k in labelled],
                                 [POINTS[v] for v in labelled.values()])
    return out


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs the judge model
    import argparse

    from opspilot.common.config import get_settings
    from opspilot.common.llm import build_model, start_run
    from opspilot.eval.golden import load_golden
    from opspilot.eval.run_knowledge_eval import read_rows
    from opspilot.ingest.corpus import TenantStore

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--golden", type=Path, default=Path("eval/golden_set.jsonl"))
    ap.add_argument("--system", default="full")
    ap.add_argument("--baseline", default="naive")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--human", type=Path, default=None, help="jsonl of {id, verdict} hand grades")
    args = ap.parse_args(argv)
    settings = get_settings()
    judge_id = settings.models.judge
    if not judge_id:
        raise SystemExit("models.judge is not set")
    start_run(settings, cap_usd=settings.models.max_cost_usd_per_eval_run)
    items = load_golden(args.golden)
    rows = {s: read_rows(args.run_dir / f"knowledge_{s}.jsonl") for s in (args.system, args.baseline)}
    texts: dict[str, str] = {}
    for tenant in {i.tenant for i in items}:
        for c in TenantStore(settings.data_dir, tenant).load_chunks():
            texts[c.doc_id] = texts.get(c.doc_id, "") + "\n" + c.text

    def evidence_for(row) -> str:
        return "\n\n".join(texts.get(d, "")[:3000] for d in dict.fromkeys(row.cited_doc_ids))[:9000]
    human = None
    if args.human and args.human.exists():
        human = {r["id"]: r["verdict"] for r in map(json.loads, args.human.read_text(encoding="utf-8").splitlines()) if r}
    out = run_audit(build_model(judge_id, settings), items, rows, evidence_for=evidence_for, system=args.system,
                    baseline=args.baseline, n=args.n, cache=args.run_dir / "judge_cache.jsonl", human=human)
    (args.run_dir / "judge_audit.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    md = report_markdown(judge_id=judge_id, agreement_=out["agreement"], position=out["position"],
                         length=out["length"], ppi=out["ppi"])
    md += (f"\nJudge accuracy ({args.system}, {out['items']} items, correct=1, partial=0.5): {out['judge_accuracy']}\n"
           f"Pairwise {args.system} vs {args.baseline} (win counts only if it holds in both orders): {out['pairwise']}\n"
           f"Claim-level ({out['claims']['items']} answers): precision {out['claims']['precision']}, "
           f"recall {out['claims']['recall']}, faithfulness {out['claims']['faithfulness']}\n")
    (args.run_dir / "judge_audit.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
