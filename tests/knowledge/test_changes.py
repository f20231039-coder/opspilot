from opspilot.knowledge.version_graph.changes import ApiChange, ChangeIndex


def change(old, new, kind, version="2.0"):
    return ApiChange(tenant="tenant_a", old_symbol=old, new_symbol=new, change=kind, version=version,
                     evidence="table row", source_doc="migration")


INDEX = ChangeIndex([
    change("validator", "field_validator", "renamed"),
    change("BaseModel.dict", "BaseModel.model_dump", "renamed"),
    change("pydantic.v1.Config", None, "removed"),
    change("parse_obj_as", "TypeAdapter", "deprecated", version="1.10"),
])


def test_lookup_by_old_or_new_symbol_and_dotted_suffix():
    assert [c.new_symbol for c in INDEX.lookup("validator")] == ["field_validator"]
    assert [c.old_symbol for c in INDEX.lookup("field_validator")] == ["validator"]
    assert [c.old_symbol for c in INDEX.lookup("pydantic.validator")] == ["validator"]
    assert [c.new_symbol for c in INDEX.lookup("dict")] == ["BaseModel.model_dump"]
    assert INDEX.lookup("nothing") == []


def test_since_version():
    assert {c.old_symbol for c in INDEX.since("2.0")} == {"validator", "BaseModel.dict", "pydantic.v1.Config"}
    assert len(INDEX.since("1.10")) == 4
