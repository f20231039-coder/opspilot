import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage

from opspilot.common import llm
from opspilot.common.config import ModelSettings, Settings


class FakeQuotaError(Exception):
    """Stand-in for a provider's 429 / RESOURCE_EXHAUSTED error."""


class QuotaModel(FakeListChatModel):
    def __init__(self) -> None:
        super().__init__(responses=["never"])

    def _call(self, *args, **kwargs):
        raise FakeQuotaError("429 RESOURCE_EXHAUSTED")


class CountingModel(FakeListChatModel):
    calls: int = 0

    def _call(self, *args, **kwargs):
        self.calls += 1
        return super()._call(*args, **kwargs)


@pytest.fixture
def quota_errors(monkeypatch):
    monkeypatch.setattr(llm, "QUOTA_ERRORS", (FakeQuotaError,))


def settings_with(**models) -> Settings:
    base = {"small": "google_genai:s", "strong": "google_genai:g", "fallback": None, "judge": None}
    return Settings(models=ModelSettings(**{**base, **models}))


def test_get_chat_model_unknown_role_raises():
    with pytest.raises(ValueError, match="role"):
        llm.get_chat_model("huge", settings=settings_with())


def test_judge_unset_raises_model_not_configured():
    with pytest.raises(llm.ModelNotConfigured, match="judge"):
        llm.get_chat_model("judge", settings=settings_with())


def test_builds_primary_by_model_id(monkeypatch):
    built = []
    monkeypatch.setattr(llm, "build_model", lambda model_id, s: built.append(model_id) or FakeListChatModel(responses=["hi"]))
    model = llm.get_chat_model("small", settings=settings_with())
    assert built == ["google_genai:s"]
    assert model.invoke("x").content == "hi"


def test_fallback_used_on_quota_error(monkeypatch, quota_errors):
    models = {"google_genai:s": QuotaModel(), "bedrock_converse:b": FakeListChatModel(responses=["ok"])}
    monkeypatch.setattr(llm, "build_model", lambda model_id, s: models[model_id])
    model = llm.get_chat_model("small", settings=settings_with(fallback="bedrock_converse:b"))
    assert model.invoke("x").content == "ok"


def test_quota_without_fallback_raises_quota_exhausted(monkeypatch, quota_errors):
    monkeypatch.setattr(llm, "build_model", lambda model_id, s: QuotaModel())
    model = llm.get_chat_model("small", settings=settings_with())
    with pytest.raises(llm.QuotaExhausted, match="google_genai:s"), llm.quota_guard("google_genai:s"):
        model.invoke("x")


def test_quota_guard_leaves_other_errors_alone(quota_errors):
    with pytest.raises(KeyError), llm.quota_guard("m"):
        raise KeyError("not a quota problem")


def test_cache_hit_avoids_second_call(tmp_path):
    model = CountingModel(responses=["a", "b"])
    llm.enable_llm_cache(tmp_path / "llm.sqlite")
    try:
        first = model.invoke("same prompt").content
        second = model.invoke("same prompt").content
    finally:
        llm.disable_llm_cache()
    assert first == second == "a"
    assert model.calls == 1
    assert (tmp_path / "llm.sqlite").exists()


def test_rate_limiter_shared_per_model_id():
    s = settings_with()
    s.models.requests_per_minute = {"google_genai:s": 30}
    a = llm.rate_limiter_for("google_genai:s", s)
    assert a is llm.rate_limiter_for("google_genai:s", s)
    assert a.requests_per_second == pytest.approx(0.5)
    assert llm.rate_limiter_for("google_genai:other", s) is None


def test_ai_message_type_passthrough(monkeypatch):
    monkeypatch.setattr(llm, "build_model", lambda model_id, s: FakeListChatModel(responses=["z"]))
    assert isinstance(llm.get_chat_model("strong", settings=settings_with()).invoke("x"), AIMessage)


def test_build_model_passes_timeout_and_retries(monkeypatch):
    seen = {}

    def fake_init(model_id, **kwargs):
        seen.update(kwargs, model_id=model_id)
        return FakeListChatModel(responses=["x"])

    from langchain import chat_models

    monkeypatch.setattr(chat_models, "init_chat_model", fake_init)
    llm.build_model("google_genai:s", settings_with())
    assert seen["model_id"] == "google_genai:s"
    assert seen["timeout"] == 120 and seen["max_retries"] == 2


def test_bedrock_mantle_model_uses_the_regional_openai_endpoint_and_api_key(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-bearer")
    monkeypatch.setenv("AWS_REGION", "ap-southeast-2")
    s = settings_with(fallback="bedrock_mantle:qwen.q-instruct")
    s.models.prices = {"bedrock_mantle:qwen.q-instruct": (0.45, 1.8)}
    model = llm.build_model("bedrock_mantle:qwen.q-instruct", s)
    assert model.model_name == "qwen.q-instruct"
    assert str(model.openai_api_base) == "https://bedrock-mantle.ap-southeast-2.api.aws/v1"
    assert model.openai_api_key.get_secret_value() == "test-bearer"
    assert model.temperature == 0 and model.max_retries == s.models.max_retries


def test_paid_model_without_a_price_is_refused(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-bearer")
    for model_id in ("bedrock_mantle:qwen.q-instruct", "bedrock_converse:qwen.q-v1:0"):
        with pytest.raises(llm.ModelNotConfigured, match="price"):
            llm.build_model(model_id, settings_with())


def test_mantle_without_an_api_key_is_refused(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    s = settings_with()
    s.models.prices = {"qwen.q-instruct": (0.45, 1.8)}
    with pytest.raises(llm.ModelNotConfigured, match="AWS_BEARER_TOKEN_BEDROCK"):
        llm.build_model("bedrock_mantle:qwen.q-instruct", s)


class UsageModel(FakeListChatModel):
    """Returns a reply carrying token usage, like a real provider."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult

        msg = AIMessage(content="ok", usage_metadata={"input_tokens": 1_000_000, "output_tokens": 0, "total_tokens": 1_000_000},
                        response_metadata={"model_name": "qwen.q-instruct"})
        return ChatResult(generations=[ChatGeneration(message=msg)])


def test_every_model_reports_to_the_run_cost_tracker_and_the_cap_stops_the_run(monkeypatch):
    from opspilot.common.cost import CostCapExceeded

    s = settings_with()
    s.models.prices = {"qwen.q-instruct": (0.45, 1.8)}
    s.models.max_cost_usd_per_run = 1.0
    monkeypatch.setattr(llm, "_provider_model", lambda model_id, settings, **kw: UsageModel(responses=["ok"], callbacks=kw["callbacks"]))
    tracker = llm.start_run(s)
    model = llm.get_chat_model("small", settings=s)
    model.invoke("x")                                   # $0.45: under the cap
    assert tracker.spent == pytest.approx(0.45) and llm.run_tracker() is tracker
    model.invoke("x")                                   # $0.90
    with pytest.raises(CostCapExceeded):
        model.invoke("x")                               # $1.35 > $1.00
    assert llm.start_run(s).spent == 0.0                # a new run starts from zero


def test_mantle_quota_and_outage_errors_count_as_cannot_serve():
    import openai

    for name in ("RateLimitError", "APIConnectionError", "InternalServerError", "PermissionDeniedError"):
        assert issubclass(getattr(openai, name), llm.QUOTA_ERRORS)


def test_mantle_region_setting_overrides_aws_region(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-bearer")
    monkeypatch.setenv("AWS_REGION", "ap-southeast-2")
    s = settings_with()
    s.models.prices = {"qwen.q-instruct": (0.45, 1.8)}
    s.models.mantle_region = "ap-south-1"
    model = llm.build_model("bedrock_mantle:qwen.q-instruct", s)
    assert str(model.openai_api_base) == "https://bedrock-mantle.ap-south-1.api.aws/v1"


def test_a_run_can_have_its_own_cap():
    s = settings_with()
    assert llm.start_run(s).cap_usd == s.models.max_cost_usd_per_run
    assert llm.start_run(s, cap_usd=0.5).cap_usd == 0.5


def test_eval_runs_get_the_larger_eval_cap():
    s = settings_with()
    assert s.models.max_cost_usd_per_eval_run == 0.50 and s.models.max_cost_usd_per_run == 0.05


def test_wrapped_langchain_rate_limit_timeout_and_connection_errors_count_as_cannot_serve():
    """langchain-google-genai wraps google.genai's 429 as GoogleRateLimitError (not an APIError)."""
    from langchain_core.exceptions import (
        ModelConnectionError,
        ModelRateLimitError,
        ModelTimeoutError,
    )
    from langchain_google_genai.chat_models import GoogleRateLimitError

    for cls in (ModelRateLimitError, ModelConnectionError, ModelTimeoutError, GoogleRateLimitError):
        assert issubclass(cls, llm.QUOTA_ERRORS)
    from langchain_core.exceptions import ModelInvalidRequestError

    assert not issubclass(ModelInvalidRequestError, llm.QUOTA_ERRORS)  # a bad request is a bug, not an outage
