from helpers import make_doc

from opspilot.ingest.adapters.pydantic_docs.pages import load_redirects, match_pages, page_edges


def page(label, rel):
    slug = rel.removesuffix(".md").replace("/", "_")
    return make_doc(doc_id=f"pyd_{label}_{slug}", tenant="tenant_a", version=label, refs=[],
                    attrs={"path": rel, "tag": "t"})


V1 = [page("1.10", p) for p in ("index.md", "usage/validators.md", "usage/types.md", "usage/mypy.md",
                                  "blog/pydantic-v2.md", "usage/models.md")]
V2 = [page("2.x", p) for p in ("index.md", "concepts/validators.md", "concepts/types.md", "api/types.md",
                                 "integrations/mypy.md", "concepts/models.md", "api/models.md")]
REDIRECTS = {"usage/mypy.md": "integrations/mypy.md", "usage/types.md": "concepts/types.md#custom-types",
             "usage/gone.md": "nowhere.md"}


def test_matching_by_redirect_path_and_unique_file_name():
    matches = match_pages(V1, V2, REDIRECTS)
    assert matches["pyd_1.10_index"] == "pyd_2.x_index"                       # same path
    assert matches["pyd_1.10_usage_mypy"] == "pyd_2.x_integrations_mypy"       # redirect
    assert matches["pyd_1.10_usage_types"] == "pyd_2.x_concepts_types"         # redirect with an #anchor
    assert matches["pyd_1.10_usage_validators"] == "pyd_2.x_concepts_validators"  # unique file name
    assert matches["pyd_1.10_usage_models"] == "pyd_2.x_concepts_models"       # concepts/ beats api/
    assert "pyd_1.10_blog_pydantic-v2" not in matches


def test_curated_moves_extend_the_redirects():
    v1 = [page("1.10", "usage/exporting_models.md")]
    v2 = [page("2.x", "concepts/serialization.md")]
    assert match_pages(v1, v2, {}) == {}
    assert match_pages(v1, v2, {"usage/exporting_models.md": "concepts/serialization.md"}) == \
        {"pyd_1.10_usage_exporting_models": "pyd_2.x_concepts_serialization"}


def test_page_edges():
    edges = page_edges(V1, V2, REDIRECTS, removed_by="pyd_release_2.0")
    by_target = {e.target_doc: e for e in edges}
    sup = by_target["pyd_1.10_usage_validators"]
    assert (sup.source_doc, sup.type, sup.method, sup.confidence, sup.effective_version) == \
        ("pyd_2.x_concepts_validators", "supersedes", "version_history", 1.0, "2.0")
    gone = by_target["pyd_1.10_blog_pydantic-v2"]
    assert (gone.source_doc, gone.type, gone.method, gone.confidence, gone.effective_version) == \
        ("pyd_release_2.0", "removed_in", "version_history", 0.9, "2.0")
    assert len(edges) == len(V1) and all(e.tenant == "tenant_a" for e in edges)


def test_redirects_read_from_mkdocs_yaml_with_python_tags(tmp_path):
    (tmp_path / "mkdocs.yml").write_text(
        "site_name: x\nmarkdown_extensions:\n  - pymdownx.emoji:\n"
        "      emoji_index: !!python/name:material.extensions.emoji.twemoji\n"
        "plugins:\n  - social:\n      enabled: !ENV [CI, false]\n  - redirects:\n      redirect_maps:\n        'usage/mypy.md': 'integrations/mypy.md'\n",
        encoding="utf-8")
    assert load_redirects(tmp_path / "mkdocs.yml") == {"usage/mypy.md": "integrations/mypy.md"}
    assert load_redirects(tmp_path / "missing.yml") == {}
