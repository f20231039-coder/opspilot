"""Assemble reports/eval_report.md from the result files that exist (plan E4).

    uv run python -m opspilot.eval.build_report [--results eval/results] [--out reports/eval_report.md]

Each section is copied from its run's own report (title dropped); a missing run says "Not run yet".
Case studies are hand-written in reports/case_studies.md.
"""

import argparse
from pathlib import Path

SECTIONS = [
    ("Knowledge ablation (frozen golden set)", ["knowledge_ablation.md", "knowledge_ablation_notes.md"]),
    ("Accuracy experiments (practice set)", ["phase_q.md"]),
    ("Agent trajectories (scenarios)", ["agent/agent_eval.md"]),
    ("Red-team (before / after guardrails)", ["redteam/redteam.md"]),
    ("Judge audit", ["judge_audit.md"]),
]
PREAMBLE = """# OpsPilot evaluation report

Evaluation data (golden set, practice set, scenarios, attacks) is AI-drafted from official sources and
frozen by sha256 before any run; nothing was tuned on the golden set. Company tables named
`synthetic_*` are synthetic. Every number below comes from a run whose rows are in `eval/results/`.
"""


def _body(text: str) -> str:
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip()


def build_report(results: Path, *, case_studies: str | None) -> str:
    parts = [PREAMBLE]
    for title, files in SECTIONS:
        found = [results / f for f in files if (results / f).exists()]
        body = "\n\n".join(_body(f.read_text(encoding="utf-8")) for f in found) if found else \
            "Not run yet (code and offline tests are in place; the model run is pending)."
        parts.append(f"## {title}\n\n{body}\n")
    if case_studies:
        parts.append(case_studies.strip() + "\n")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - file plumbing
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", type=Path, default=Path("eval/results"))
    ap.add_argument("--out", type=Path, default=Path("reports/eval_report.md"))
    args = ap.parse_args(argv)
    cases = args.out.parent / "case_studies.md"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(build_report(args.results, case_studies=cases.read_text(encoding="utf-8") if cases.exists()
                                     else None), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
