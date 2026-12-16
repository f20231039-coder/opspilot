import pytest
from pydantic import ValidationError

from opspilot.tenancy.context import (
    TenantConfig,
    TenantContext,
    UnknownTenant,
    UnknownUser,
    context_for,
    get_tenant,
    load_tenants,
)


def tenants():
    return load_tenants()


def test_repo_config_has_two_tenants_with_four_roles_each():
    t = tenants()
    assert set(t) == {"tenant_a", "tenant_b"}
    assert t["tenant_a"].display_name == "Orbit Labs" and t["tenant_b"].display_name == "Kestrel Pay"
    for cfg in t.values():
        assert {u.role for u in cfg.demo_users} == {"viewer", "operator", "approver", "admin"}
    assert t["tenant_b"].adapters == ["rbi_slice"]
    assert t["tenant_a"].collection != t["tenant_b"].collection
    assert t["tenant_a"].db_path != t["tenant_b"].db_path


def test_context_for_resolves_user_to_tenant_and_role():
    ctx = context_for("kestrel-approver", tenants())
    assert (ctx.tenant_id, ctx.user_id, ctx.role) == ("tenant_b", "kestrel-approver", "approver")
    assert ctx.config.display_name == "Kestrel Pay"
    with pytest.raises(ValidationError):
        ctx.role = "admin"  # frozen


def test_unknown_user_raises():
    with pytest.raises(UnknownUser, match="nobody"):
        context_for("nobody", tenants())


def test_unknown_tenant_lists_known_ones():
    with pytest.raises(UnknownTenant, match="tenant_c.*tenant_a, tenant_b"):
        get_tenant(tenants(), "tenant_c")


def test_user_ids_must_be_unique_across_tenants(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text("""
a: {name: a, display_name: A, adapters: [], db_path: a.db, collection: a, allowed_tools: [],
    demo_users: [{user_id: same, role: viewer}]}
b: {name: b, display_name: B, adapters: [], db_path: b.db, collection: b, allowed_tools: [],
    demo_users: [{user_id: same, role: admin}]}
""", encoding="utf-8")
    with pytest.raises(ValueError, match="same"):
        load_tenants(p)


def test_key_must_match_name(tmp_path):
    p = tmp_path / "t.yaml"
    p.write_text("a: {name: b, display_name: A, adapters: [], db_path: a.db, collection: a, "
                 "allowed_tools: [], demo_users: []}", encoding="utf-8")
    with pytest.raises(ValueError, match="'a'.*'b'"):
        load_tenants(p)


def test_one_source_adapter_per_tenant():
    with pytest.raises(ValidationError):
        TenantConfig(name="a", display_name="A", adapters=["x", "y"], db_path="a.db", collection="a",
                     demo_users=[], allowed_tools=[])


def test_context_type_is_exported():
    assert TenantContext.model_config.get("frozen") is True
