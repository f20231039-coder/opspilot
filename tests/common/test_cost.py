import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from opspilot.common.cost import CostCallbackHandler, CostCapExceeded, CostTracker


def test_cost_tracker_cap():
    t = CostTracker(cap_usd=1.5, prices={"m": (1.0, 2.0)})
    with pytest.raises(CostCapExceeded):
        t.add("m", input_tokens=1_000_000, output_tokens=500_000)
    assert t.spent == pytest.approx(2.0)


def test_unknown_or_free_model_costs_nothing_but_counts_tokens():
    t = CostTracker(cap_usd=0.05, prices={})
    t.add("gemini-free", input_tokens=10, output_tokens=5)
    assert t.spent == 0.0
    assert t.tokens == {"gemini-free": (10, 5)}


def test_prices_match_with_or_without_provider_prefix():
    t = CostTracker(cap_usd=10, prices={"bedrock_converse:qwen.qwen3-32b-v1:0": (1.0, 1.0)})
    t.add("qwen.qwen3-32b-v1:0", input_tokens=1_000_000, output_tokens=0)
    assert t.spent == pytest.approx(1.0)


def test_callback_reads_usage_metadata():
    t = CostTracker(cap_usd=10, prices={"m": (1.0, 1.0)})
    msg = AIMessage(content="x", usage_metadata={"input_tokens": 1_000_000, "output_tokens": 0, "total_tokens": 1_000_000},
                    response_metadata={"model_name": "m"})
    CostCallbackHandler(t).on_llm_end(LLMResult(generations=[[ChatGeneration(message=msg)]]))
    assert t.spent == pytest.approx(1.0)
