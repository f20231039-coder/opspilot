"""Token and cost accounting with a hard per-run cap."""

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult


class CostCapExceeded(RuntimeError):
    """The run spent more than its configured cap."""


def _bare(model_id: str) -> str:
    """'bedrock_converse:qwen.qwen3-32b-v1:0' -> 'qwen.qwen3-32b-v1:0'."""
    provider, sep, rest = model_id.partition(":")
    return rest if sep and provider.replace("_", "").isalpha() and "." not in provider else model_id


PARTIAL_ALLOWANCE = 0.25  # share of the cap the partial answer may still spend after the cap stops a run


class CostTracker:
    def __init__(self, cap_usd: float, prices: dict[str, tuple[float, float]] | None = None) -> None:
        self.cap_usd = cap_usd
        self._prices = {_bare(k): v for k, v in (prices or {}).items()}
        self.spent = 0.0
        self.capped = False
        self.tokens: dict[str, tuple[int, int]] = {}

    def add(self, model: str, *, input_tokens: int, output_tokens: int) -> None:
        name = _bare(model)
        seen_in, seen_out = self.tokens.get(name, (0, 0))
        self.tokens[name] = (seen_in + input_tokens, seen_out + output_tokens)
        price_in, price_out = self._prices.get(name, (0.0, 0.0))
        self.charge_usd((input_tokens * price_in + output_tokens * price_out) / 1_000_000)

    def charge_usd(self, amount: float) -> None:
        """Add spend measured elsewhere (e.g. by a tool server's own model calls) to this run."""
        self.spent += amount
        # The first trip stops the agents; the run then writes a partial answer, which may spend up to
        # PARTIAL_ALLOWANCE of the cap more. Past that, every call stops (an eval run never runs on unchecked).
        limit = self.cap_usd * (1 + PARTIAL_ALLOWANCE) if self.capped else self.cap_usd
        if self.spent > limit:
            self.capped = True
            raise CostCapExceeded(f"spent ${self.spent:.4f} > cap ${self.cap_usd:.4f}")


class CostCallbackHandler(BaseCallbackHandler):
    """Feeds every chat-model response's usage_metadata into a CostTracker."""

    raise_error = True  # let CostCapExceeded stop the run

    def __init__(self, tracker) -> None:
        """`tracker`: a CostTracker, or a function returning the current run's tracker (looked up per call,
        so models built once - as the API builds them - still charge each run separately)."""
        self._tracker = tracker

    @property
    def tracker(self) -> CostTracker:
        return self._tracker() if callable(self._tracker) else self._tracker

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for gen in generations:
                message = getattr(gen, "message", None)
                usage = getattr(message, "usage_metadata", None)
                if not usage:
                    continue
                meta = getattr(message, "response_metadata", {}) or {}
                model = meta.get("model_name") or meta.get("model_id") or meta.get("model") or "unknown"
                self.tracker.add(model, input_tokens=usage.get("input_tokens", 0),
                                 output_tokens=usage.get("output_tokens", 0))
