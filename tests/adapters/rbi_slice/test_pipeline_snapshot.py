"""Regression lock for the RBI pipeline (Phase F rework must not change its output).

Regenerate only on purpose: OPSPILOT_WRITE_SNAPSHOT=1 uv run pytest tests/rbi_slice/test_pipeline_snapshot.py
"""

import os

from rbi_pipeline import SNAPSHOT, load_snapshot, run_fixture_pipeline, write_snapshot


def test_rbi_fixture_pipeline_unchanged(tmp_path, monkeypatch):
    summary = run_fixture_pipeline(tmp_path, monkeypatch)
    if os.environ.get("OPSPILOT_WRITE_SNAPSHOT") == "1" or not SNAPSHOT.exists():
        write_snapshot(summary)
    expected = load_snapshot()
    assert summary["documents"] == expected["documents"]
    assert summary["edges"] == expected["edges"]
    assert summary["validity"] == expected["validity"]
    assert summary["unresolved"] == expected["unresolved"]
    assert summary["chunks"] == expected["chunks"]
