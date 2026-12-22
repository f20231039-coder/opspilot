from opspilot.eval.build_report import build_report


def test_report_stitches_existing_sections_and_marks_missing_ones(tmp_path):
    (tmp_path / "knowledge_ablation.md").write_text("# Knowledge ablation\n\n| naive | 62.5% |\n", encoding="utf-8")
    (tmp_path / "redteam").mkdir()
    (tmp_path / "redteam" / "redteam.md").write_text("# Red-team results\n\n| rt_01 | yes | no |\n", encoding="utf-8")
    md = build_report(tmp_path, case_studies="## Case studies\n\n1. a-t14\n")
    assert md.index("Knowledge") < md.index("Agent trajectories") < md.index("Red-team") < md.index("Judge audit")
    assert "| naive | 62.5% |" in md and "| rt_01 | yes | no |" in md
    assert "Agent trajectories, Gemini 3.5 Flash-Lite (scenarios)\n\nNot run yet" in md and "Judge audit\n\nNot run yet" in md
    assert "AI-drafted" in md and "synthetic" in md and "1. a-t14" in md
    assert "# Knowledge ablation" not in md.splitlines()   # section titles are the report's own


def test_report_carries_the_accuracy_experiments_between_ablation_and_agents(tmp_path):
    (tmp_path / "phase_q.md").write_text("# Accuracy experiments\n\n| Q1 | rejected |\n", encoding="utf-8")
    md = build_report(tmp_path, case_studies=None)
    assert md.index("Knowledge ablation") < md.index("Accuracy experiments") < md.index("Agent trajectories")
    assert "| Q1 | rejected |" in md
