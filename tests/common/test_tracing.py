from opspilot.common import tracing

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def test_trace_config_without_keys_has_metadata_and_no_callbacks(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    cfg = tracing.trace_config(tenant_id="tenant_a", run_id="r1", user_id="u1")
    assert cfg["callbacks"] == []
    assert cfg["metadata"]["tenant_id"] == "tenant_a"
    assert cfg["metadata"]["run_id"] == "r1" and cfg["metadata"]["user_id"] == "u1"
    assert cfg["tags"] == ["tenant_a"]


def test_trace_config_with_keys_adds_handler_and_langfuse_fields(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    sentinel = object()
    monkeypatch.setattr(tracing, "make_handler", lambda: sentinel)
    cfg = tracing.trace_config(tenant_id="tenant_b", run_id="r2", user_id="u2")
    assert cfg["callbacks"] == [sentinel]
    assert cfg["metadata"]["langfuse_user_id"] == "u2"
    assert cfg["metadata"]["langfuse_session_id"] == "r2"
    assert cfg["metadata"]["langfuse_tags"] == ["tenant_b"]


def test_extra_callbacks_are_kept(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    extra = object()
    assert tracing.trace_config(tenant_id="t", run_id="r", user_id="u", callbacks=[extra])["callbacks"] == [extra]
