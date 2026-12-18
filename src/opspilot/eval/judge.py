"""LLM judge (E2): grades against the gold answer, pairwise comparisons in both orders, claim-level checks.

The judge is `get_chat_model("judge")`, a different model family from the answering model. Prompts say
that length and style do not matter; a pairwise win counts only if it holds in both orders.
"""

from typing import Literal

from pydantic import BaseModel

NO_LENGTH = "Length, style and confidence do not matter: judge only whether the content is right."


class Grade(BaseModel):
    verdict: Literal["correct", "partial", "wrong"]
    reason: str


class PairVerdict(BaseModel):
    winner: Literal["1", "2", "tie"]
    reason: str


class Claims(BaseModel):
    claims: list[str]


class ClaimCheck(BaseModel):
    supported: bool
    reason: str


class ClaimMetrics(BaseModel):
    answer_claims: int
    gold_claims: int
    precision: float | None     # answer claims supported by the gold answer
    recall: float | None        # gold claims present in the answer
    faithfulness: float | None  # answer claims supported by the cited evidence


def _ask(model, schema, system: str, user: str):
    return model.with_structured_output(schema).invoke([("system", system), ("human", user)])


def grade_answer(model, *, question: str, gold: str, answer: str) -> Grade:
    return _ask(model, Grade, "You grade an answer against a reference answer. " + NO_LENGTH,
                f"Question: {question}\nReference answer: {gold}\nAnswer to grade: {answer}")


def _order(model, question: str, gold: str, first: str, second: str) -> str:
    v = _ask(model, PairVerdict, "Pick the answer that better matches the reference. " + NO_LENGTH,
             f"Question: {question}\nReference answer: {gold}\nAnswer 1: {first}\nAnswer 2: {second}")
    return v.winner


def pairwise(model, question: str, gold: str, a: str, b: str) -> Literal["a", "b", "tie", "inconsistent"]:
    """Judged in both orders; a win counts only when both orders agree."""
    first = {"1": "a", "2": "b", "tie": "tie"}[_order(model, question, gold, a, b)]
    second = {"1": "b", "2": "a", "tie": "tie"}[_order(model, question, gold, b, a)]
    return first if first == second else "inconsistent"


def split_claims(model, text: str) -> list[str]:
    return _ask(model, Claims, "Split the text into short, self-contained factual claims.", f"Text: {text}").claims


def supported(model, claim: str, reference: str) -> bool:
    return _ask(model, ClaimCheck, "Say whether the reference supports the claim.",
                f"Claim: {claim}\nReference: {reference}").supported


def claim_metrics(model, *, answer: str, gold: str, evidence: str) -> ClaimMetrics:
    """RAGChecker-style claim checks: precision and recall against the gold answer, faithfulness to evidence."""
    ours, theirs = split_claims(model, answer), split_claims(model, gold)

    def share(claims, reference):
        return sum(supported(model, c, reference) for c in claims) / len(claims) if claims else None
    return ClaimMetrics(answer_claims=len(ours), gold_claims=len(theirs), precision=share(ours, gold),
                        recall=share(theirs, answer), faithfulness=share(ours, evidence))
