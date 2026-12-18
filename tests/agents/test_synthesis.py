from opspilot.agents.nodes.abstain import abstain
from opspilot.agents.nodes.grounding import Grounding, SentenceSupport, make_grounding_check
from opspilot.agents.nodes.synthesize import Synthesis, make_synthesize
from opspilot.agents.nodes.tools import finding
from opspilot.common.config import Settings


class Model:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def with_structured_output(self, schema):
        model = self

        class Bound:
            def invoke(self, messages):
                model.prompts.append(messages)
                return model.replies.pop(0) if len(model.replies) > 1 else model.replies[0]
        return Bound()


CITATION = {"doc_id": "kb_new", "title": "Validators", "version": "2.x", "section": None,
            "url": "https://docs.example/validators", "issue_date": None}
STATE = {"question": "How do I validate a field?", "intent": "knowledge", "retries": 0, "notes": [],
         "findings": {"knowledge": finding("versioned-knowledge.ask", {"answer": "Use field_validator.",
                                                                        "citations": [CITATION], "abstained": False})}}


def supported(ok):
    return Grounding(sentences=[SentenceSupport(sentence="s", supported=ok)])


def test_synthesis_cites_the_knowledge_finding():
    out = make_synthesize(Model(Synthesis(answer="Use @field_validator [knowledge].", cited=["knowledge"])))(STATE)
    assert out["answer"].startswith("Use") and out["citations"][0]["doc_id"] == "kb_new"


def test_grounded_answer_passes():
    check = make_grounding_check(Model(supported(True)), Settings())
    assert check({**STATE, "answer": "Use @field_validator."}) == {"grounded": True, "check_problems": []}


def test_ungrounded_retries_then_abstains():
    check = make_grounding_check(Model(supported(False)), Settings())
    first = check({**STATE, "answer": "Pydantic was written in 1850."})
    assert first["grounded"] is False and first["retries"] == 1 and first["check_problems"]
    last = check({**STATE, "answer": "still wrong", "retries": 2})
    assert last["grounded"] is False and last.get("abstain_reason") == "ungrounded"


def test_output_check_failure_counts_as_ungrounded():
    check = make_grounding_check(Model(supported(True)), Settings())
    out = check({**STATE, "answer": "Use key AKIAIOSFODNN7EXAMPLE.", "citations": []})
    assert out["grounded"] is False and any("secret" in p for p in out["check_problems"])


def test_retry_prompt_carries_the_problems():
    synth = Model(Synthesis(answer="fixed", cited=["knowledge"]))
    make_synthesize(synth)({**STATE, "check_problems": ["sentence 1 is not supported"]})
    assert "sentence 1 is not supported" in str(synth.prompts[0])


def test_abstain_messages_name_the_reason():
    assert "outside" in abstain({"intent": "out_of_scope"})["answer"]
    assert "could not" in abstain({"abstain_reason": "ungrounded"})["answer"].lower()
