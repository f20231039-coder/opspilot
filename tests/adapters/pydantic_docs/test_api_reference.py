import textwrap

import pytest

from opspilot.ingest.adapters.pydantic_docs.api_reference import ApiRenderer, expand_page


@pytest.fixture
def renderer(tmp_path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""Pkg docs."""\nfrom .mod import Thing\n\n__all__ = ["Thing"]\n')
    (pkg / "mod.py").write_text(textwrap.dedent('''
        """Things and helpers."""

        LIMIT: int = 10
        """The largest allowed size."""


        class Thing(dict):
            """A thing.

            It holds items.
            """

            size: int = 3
            """How many items."""

            def run(self, x: int, *, fast: bool = False) -> str:
                """Run it on x."""

            def _private(self):
                """Hidden."""


        def helper(a, b=1):
            """Help with a and b."""


        def _internal():
            """Not documented."""
    '''))
    return ApiRenderer([tmp_path])


def test_module_page_renders_public_members_with_signatures_and_docstrings(renderer):
    md = expand_page("# Mod\n\n::: pkg.mod\n", renderer)
    for expected in ("Things and helpers.", "## Thing", "class Thing(dict)", "A thing.", "It holds items.",
                     "### Thing.run", "def run(self, x: int, *, fast: bool = False) -> str", "Run it on x.",
                     "Thing.size", "How many items.", "## helper", "def helper(a, b=1)", "Help with a and b.",
                     "LIMIT", "The largest allowed size."):
        assert expected in md, expected
    assert "_private" not in md and "_internal" not in md and ":::" not in md


def test_members_option_limits_what_is_rendered(renderer):
    stub = "::: pkg.mod\n    options:\n      members:\n        - helper\n"
    md = expand_page(stub, renderer)
    assert "## helper" in md and "## Thing" not in md and "options:" not in md


def test_object_path_renders_that_object(renderer):
    md = expand_page("::: pkg.mod.Thing\n", renderer)
    assert md.startswith("## Thing") and "Thing.run" in md


def test_unknown_module_gives_none_so_the_page_is_excluded(renderer):
    assert expand_page("# Missing\n\n::: nowhere.at_all\n", renderer) is None


def test_partly_unknown_page_keeps_what_rendered(renderer):
    md = expand_page("::: pkg.mod.helper\n\n::: nowhere.at_all\n", renderer)
    assert "## helper" in md and "nowhere" not in md


def test_pages_without_directives_are_unchanged(renderer):
    assert expand_page("# Plain\n\nText.\n", renderer) == "# Plain\n\nText.\n"
