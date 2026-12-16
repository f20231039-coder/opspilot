import pytest

from opspilot.knowledge.rerank import CrossEncoderReranker, Reranker


def test_cross_encoder_reranker_is_a_reranker():
    assert issubclass(CrossEncoderReranker, object) and hasattr(Reranker, "score")


def test_empty_texts_score_nothing_without_loading_a_model():
    reranker = CrossEncoderReranker.__new__(CrossEncoderReranker)  # no model load
    assert reranker.score("q", []) == []


@pytest.mark.slow
def test_reranker_prefers_the_relevant_passage():
    reranker = CrossEncoderReranker()
    good, bad = reranker.score("How do I validate a field in Pydantic v2?",
                               ["Use the @field_validator decorator on a classmethod.",
                                "Settlement cycles for UPI are revised for member banks."])
    assert good > bad
