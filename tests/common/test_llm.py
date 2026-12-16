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
