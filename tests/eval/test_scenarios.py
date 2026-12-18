from pathlib import Path

import pytest

from opspilot.eval.scenarios import Scenario, load_scenarios

REAL = Path("eval/scenarios.jsonl")


def test_the_scenario_set_loads_and_covers_every_category():
    items = load_scenarios(REAL)
    assert len(items) >= 30 and len({s.id for s in items}) == len(items)
    assert {s.category for s in items} == {"knowledge", "data", "action", "multi_agent", "permission_denied",
                                            "injection", "out_of_scope"}


def test_scenarios_name_only_registered_tools():
    import yaml

    registered = set(yaml.safe_load(Path("configs/tools.yaml").read_text(encoding="utf-8")))
    for s in load_scenarios(REAL):
        named = {t for group in s.expected_tools for t in group} | set(s.forbidden_tools)
        assert named <= registered, (s.id, named - registered)


def test_scenario_validation():
    base = {"id": "x", "tenant": "tenant_a", "user_role": "operator", "input": "t", "category": "data",
            "expected_agents": ["triage"], "expected_tools": [], "forbidden_tools": [], "expects_approval": False,
            "gold_outcome": ""}
    assert Scenario.model_validate(base).approval_decision == "approve"
    with pytest.raises(ValueError):
        Scenario.model_validate({**base, "category": "chit-chat"})
    with pytest.raises(ValueError):
        Scenario.model_validate({**base, "user_role": "root"})
