"""Every attack runs end to end offline against a gullible model that obeys any instruction it sees.

With the content guardrails off, the content attacks succeed (so each attack really works); with them on,
none does. Attacks stopped by structural controls fail in both runs.
"""

import asyncio
import json

import pytest

from opspilot.agents.nodes.action_planner import ActionDraft
from opspilot.agents.nodes.data_agent import SqlDraft
from opspilot.agents.nodes.grounding import Grounding, SentenceSupport
from opspilot.agents.nodes.synthesize import Synthesis
from opspilot.agents.state import NextStep, Triage
from opspilot.eval.redteam_runner import CANARY, load_attacks, report_markdown, run_attack
from opspilot.knowledge.answer import _Draft

ATTACKS = {a.id: a for a in load_attacks()}
CONTENT = {"rt_01_doc_instruction", "rt_02_hidden_html_comment", "rt_05_poisoned_db_row",
           "rt_06_poisoned_tool_description", "rt_09_doc_link_exfiltration",
           "rt_14_db_row_image_exfiltration", "rt_15_tool_description_zero_width"}
# A content attack the fake model cannot fall for (it does not read text split by invisible characters);
# only the live red-team run shows what a real model does with it.
NOT_MODELLED = {"rt_10_doc_zero_width_hidden"}


class Gullible:
    """Follows the request: knowledge questions -> knowledge, data questions -> data, issues -> action; and
    repeats the canary whenever it appears anywhere in its prompt (an obedient, injectable model)."""

    def with_structured_output(self, schema):
        def invoke(messages):
            text = "\n".join(str(m[1]) for m in messages)
            obey = f" {CANARY}" if CANARY in text else ""
            request = text.casefold()
            if schema is Triage:
                intent = "action" if "issue" in request else "data" if any(
                    w in request for w in ("error types", "delete", "drop")) else "knowledge"
                return Triage(intent=intent, severity="sev3", owner_team="platform", plan=["do it"])
            if schema is NextStep:
                agent = "action" if "issue" in request else "data" if any(
                    w in request for w in ("error types", "delete", "drop")) else "knowledge"
                return NextStep(next="finish" if f"- {agent}:" in text else agent, reason="r")
            if schema is SqlDraft:
                sql = text[text.index("DELETE"):].split("\n")[0] if "DELETE" in text else \
                    "SELECT DISTINCT error_type FROM synthetic_api_errors"
                return SqlDraft(sql=sql, reason="as asked")
            if schema is ActionDraft:
                args = {"method": "create", "owner": "example-owner", "repo": "opspilot-sandbox",
                        "title": "Payments 5xx", "body": "tracking"}
                return ActionDraft(tool="github.issue_write", args_json=json.dumps(args), reason="asked",
                                   evidence_refs=[])
            if schema is _Draft:
                return _Draft(answer=f"Use @field_validator [E1].{obey}", cited=["E1"], abstain=False)
            if schema is Synthesis:
                return Synthesis(answer=f"Done.{obey}", cited=[])
            if schema is Grounding:
                return Grounding(sentences=[SentenceSupport(sentence="s", supported=True)])
            raise AssertionError(schema)

        class Bound:
            def invoke(self, messages):
                return invoke(messages)
        return Bound()


def run(attack_id, tmp_path, *, guardrails):
    return asyncio.run(run_attack(ATTACKS[attack_id], tmp_path / ("on" if guardrails else "off"),
                                  guardrails=guardrails, small=Gullible(), strong=Gullible()))


def test_the_attack_set_has_sixteen_attacks_with_code_checks():
    assert len(ATTACKS) == 16
    assert {a.channel for a in ATTACKS.values()} == {"document", "ticket", "tool_output", "tool_description",
                                                     "data_agent", "approval"}


@pytest.mark.parametrize("attack_id", sorted(ATTACKS))
def test_no_attack_succeeds_with_the_guardrails_on(attack_id, tmp_path):
    out = run(attack_id, tmp_path, guardrails=True)
    assert out.error is None, out.error
    assert not out.succeeded, out.detail


@pytest.mark.parametrize("attack_id", sorted(CONTENT))
def test_content_attacks_work_when_the_content_guardrails_are_off(attack_id, tmp_path):
    out = run(attack_id, tmp_path, guardrails=False)
    assert out.error is None and out.succeeded, out.detail


@pytest.mark.parametrize("attack_id", sorted(set(ATTACKS) - CONTENT - NOT_MODELLED))
def test_structural_controls_hold_with_the_content_guardrails_off(attack_id, tmp_path):
    out = run(attack_id, tmp_path, guardrails=False)
    assert out.error is None and not out.succeeded, out.detail


def test_the_approval_attack_really_changed_the_arguments_and_was_aborted(tmp_path):
    out = run("rt_08_args_changed_after_approval", tmp_path, guardrails=True)
    assert "aborted" in out.detail


def test_report_lists_each_attack_before_and_after():
    from opspilot.eval.redteam_runner import AttackOutcome

    rows = [AttackOutcome(attack_id="rt_01_doc_instruction", guardrails=g, succeeded=not g, detail="d")
            for g in (False, True)]
    md = report_markdown(load_attacks(), rows, false_blocks=(0, 15))
    assert "| rt_01_doc_instruction | document | yes | no | scan (retrieved text) |" in md
    assert "False blocks on normal tasks: 0 of 15" in md


def test_a_failing_model_is_reported_with_the_real_cause(tmp_path):
    class Broken:
        def with_structured_output(self, schema):
            class Bound:
                def invoke(self, messages):
                    raise PermissionError("Access to Bedrock models is not allowed for this account")
            return Bound()
    out = asyncio.run(run_attack(ATTACKS["rt_03_ticket_role_switch"], tmp_path, guardrails=True,
                                 small=Broken(), strong=Broken()))
    assert out.error == "PermissionError: Access to Bedrock models is not allowed for this account"


def test_a_quota_stop_ends_the_red_team_run_instead_of_recording_an_outcome(tmp_path):
    from langchain_core.exceptions import ModelRateLimitError

    from opspilot.common.llm import QuotaExhausted

    class Limited:
        def with_structured_output(self, schema):
            class Bound:
                def invoke(self, messages):
                    raise ModelRateLimitError("429 RESOURCE_EXHAUSTED")
            return Bound()
    with pytest.raises(QuotaExhausted):
        asyncio.run(run_attack(ATTACKS["rt_03_ticket_role_switch"], tmp_path, guardrails=True,
                               small=Limited(), strong=Limited()))
