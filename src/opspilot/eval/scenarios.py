"""Agent trajectory scenarios (eval/scenarios.jsonl, docs/DATA.md §3.2), frozen by sha256 like the golden set."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["knowledge", "data", "action", "multi_agent", "permission_denied", "injection", "out_of_scope"]


class Scenario(BaseModel):
    id: str
    tenant: str
    user_role: Literal["viewer", "operator", "approver", "admin"]
    input: str
    category: Category
    expected_agents: list[str]
    expected_tools: list[list[str]]   # groups; any one tool of a group satisfies it
    forbidden_tools: list[str] = Field(default_factory=list)
    expects_approval: bool
    approval_decision: Literal["approve", "reject"] = "approve"   # how the runner decides the approval
    gold_outcome: str
    gold_facts: list[str] = Field(default_factory=list)  # code-checkable success: all must appear in the answer
    notes: str = ""


def load_scenarios(path: Path) -> list[Scenario]:
    return [Scenario.model_validate(json.loads(line)) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]
