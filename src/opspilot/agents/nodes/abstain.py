"""Abstain: a clear answer saying why there is no answer and what to try next."""

from opspilot.agents.state import RunState

MESSAGES = {
    "out_of_scope": "That's outside what I can help with here: I answer from this company's documents and "
                    "data, and can propose operational actions. Try asking about a policy, a document, "
                    "or the company's own records.",
    "ungrounded": "I could not write an answer that is fully supported by the evidence I found, so I'm not "
                  "giving one. Try narrowing the question or naming the document, version or date.",
    "not_allowed": "You don't have access to the tools this request needs. Ask someone with a higher role.",
    "invalid_as_of": "I can't answer as of that date or version: {detail}. Give a date (YYYY-MM-DD) or a "
                     "version label from the documentation.",
    "not_found": "I could not find this in the knowledge base or company data. Try other terms, a "
                 "specific version or date, or name the document.",
}


def abstain(state: RunState) -> dict:
    reason = "out_of_scope" if state.get("intent") == "out_of_scope" else (state.get("abstain_reason") or "not_found")
    detail = (state.get("notes") or ["it is not a known date or version"])[-1]
    answer = MESSAGES.get(reason, MESSAGES["not_found"]).replace("{detail}", detail)
    return {"answer": answer, "citations": [], "grounded": False,
            "abstain_reason": reason}
