from opspilot.ingest.parse.markdown_parser import parse_markdown

PAGE = '''---
description: Validators in Pydantic
title: Validators
---

# Validators

Pydantic provides ways to validate data.

## Field validators

Use `@field_validator`.

```python
@field_validator("name")
def check(cls, v):

    return v.strip()
```

| Mode | Meaning |
| --- | --- |
| before | runs before |
| after | runs after |

!!! warning "Deprecated"
    `@validator` is deprecated; use `@field_validator`.

    It will be removed in V3.

!!! note
    A plain note.

--8<-- "docs/snippets/validators.md"

- first item
  continues here
- second item

### Nested {#custom-id}

Deep text.

## Model validators

Text.
'''


def doc():
    return parse_markdown(PAGE)


def by_text(fragment):
    return next(b for b in doc().blocks if fragment in b.text)


def test_title_from_front_matter_and_front_matter_removed():
    d = doc()
    assert d.title == "Validators" and d.ok and d.anchors == "section"
    assert not any("description:" in b.text for b in d.blocks)


def test_title_falls_back_to_h1_then_hint():
    assert parse_markdown("# Models\n\nText.").title == "Models"
    assert parse_markdown("Just text.", title_hint="Hint").title == "Hint"


def test_heading_levels_build_section_path():
    assert by_text("Use `@field_validator`").section_path == ["Validators", "Field validators"]
    assert by_text("Deep text").section_path == ["Validators", "Field validators", "Nested"]
    assert by_text("Text.").section_path == ["Validators", "Model validators"]
    h = next(b for b in doc().blocks if b.kind == "heading" and b.text == "Field validators")
    assert h.level == 2


def test_anchor_is_heading_slug_and_inherited():
    assert by_text("Use `@field_validator`").anchor == "field-validators"
    assert by_text("Deep text").anchor == "custom-id"  # explicit {#id} wins
    assert next(b for b in doc().blocks if b.text == "Validators").anchor == "validators"


def test_fenced_code_is_one_block_with_language_tag():
    code = [b for b in doc().blocks if b.kind == "code"]
    assert len(code) == 1
    assert code[0].text.startswith("```python\n") and code[0].text.endswith("```")
    assert "\n\n    return v.strip()" in code[0].text  # blank line inside code kept, never split


def test_table_kept_whole():
    [table] = [b for b in doc().blocks if b.kind == "table"]
    assert table.text.count("\n") == 3 and "after | runs after" in table.text


def test_admonition_becomes_text_with_title():
    warn = by_text("is deprecated")
    assert warn.kind == "text" and warn.text.startswith("Deprecated: ")
    assert by_text("It will be removed in V3").section_path == ["Validators", "Field validators"]
    assert by_text("A plain note").text.startswith("Note: ")


def test_snippet_include_is_a_marker_not_followed():
    marker = by_text("--8<--")
    assert marker.kind == "text" and "docs/snippets/validators.md" in marker.text


def test_list_items_with_continuation():
    items = [b for b in doc().blocks if b.kind == "list"]
    assert [b.text for b in items] == ["- first item continues here", "- second item"]


def test_list_item_lazy_continuation_line():
    d = parse_markdown("* `@root_validator` has been deprecated, and should be replaced with\n[`@model_validator`](x.md), which is new.\n* next\n")
    assert [b.text for b in d.blocks] == [
        "* `@root_validator` has been deprecated, and should be replaced with [`@model_validator`](x.md), which is new.",
        "* next"]


def test_code_fence_inside_admonition_stays_code():
    d = parse_markdown('!!! example\n    ```py\n    x = 1\n    ```\n')
    assert [b.kind for b in d.blocks] == ["text", "code"]
    assert d.blocks[1].text == "```py\nx = 1\n```"


def test_unclosed_fence_runs_to_end_and_duplicate_slugs_are_unique():
    d = parse_markdown("## Usage\n\nA\n\n## Usage\n\n```python\nx = 1\n")
    anchors = [b.anchor for b in d.blocks if b.kind == "heading"]
    assert anchors == ["usage", "usage_1"]
    assert d.blocks[-1].kind == "code" and "x = 1" in d.blocks[-1].text


def test_empty_document_is_a_failure():
    d = parse_markdown("---\ntitle: x\n---\n\n")
    assert d.ok is False and d.failure_reason == "no_text"
