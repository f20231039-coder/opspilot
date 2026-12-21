"""A tiny local git repo shaped like pydantic's: docs/ + HISTORY.md, tagged v1.10.0 and v2.0.0."""

import os
import subprocess
from pathlib import Path

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.org", "GIT_CONFIG_NOSYSTEM": "1"}

V1 = {
    "docs/index.md": "# Pydantic\n\nData validation using Python type hints.\n",
    "docs/usage/validators.md": "# Validators\n\nUse the `@validator` decorator.\n\n## Pre and per-item validators\n\nText.\n",
    "docs/usage/models.md": "# Models\n\nCall `.dict()` to export a model.\n",
    "HISTORY.md": "## v1.10.0 (2022-08-30)\n\n* first 1.10 release\n",
}
V2 = {
    "docs/index.md": "# Pydantic\n\nPydantic V2 is fast.\n",
    "docs/concepts/validators.md": "# Validators\n\nUse `@field_validator`.\n",
    "docs/concepts/models.md": "# Models\n\nCall `.model_dump()` to export a model.\n",
    "docs/migration.md": ("# Migration Guide\n\n| Pydantic V1 | Pydantic V2 |\n| --- | --- |\n"
                          "| `@validator` | `@field_validator` |\n| `.dict()` | `.model_dump()` |\n"
                          "\n### Changes to config\n\n* The following config settings have been renamed:\n"
                          "    * `orm_mode` \u2192 `from_attributes`\n"),
    "HISTORY.md": "## v2.0 (2023-06-30)\n\n* first 2.0 release\n\n## v1.10.0 (2022-08-30)\n\n* first 1.10 release\n",
    "docs/api/config.md": "::: pydantic.config\n",
    "docs/api/gone.md": "::: pydantic_gone_pkg.things\n",
    "pydantic/__init__.py": '"""Fixture pydantic."""\n',
    "pydantic/config.py": ('"""Configuration for Pydantic models."""\n\n\nclass ConfigDict(dict):\n'
                           '    """A TypedDict for configuring Pydantic behaviour."""\n\n'
                           '    strict: bool\n    """Whether strict validation is applied to all fields."""\n'),
}
DATES = {"v1.10.0": "2022-08-30T12:00:00+00:00", "v2.0.0": "2023-06-30T12:00:00+00:00"}


def _git(repo: Path, *args: str, date: str | None = None) -> None:
    env = dict(os.environ, **GIT_ENV)
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def make_repo(root: Path) -> str:
    repo = root / "pydantic-src"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, V1)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1", date=DATES["v1.10.0"])
    _git(repo, "tag", "v1.10.0")
    _git(repo, "rm", "-q", "-r", "docs/usage")
    _write(repo, V2)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v2", date=DATES["v2.0.0"])
    _git(repo, "tag", "v2.0.0")
    return repo.as_uri()


def sources_for(repo_url: str) -> dict:
    return {
        "repo": repo_url,
        "web_url": "https://github.com/pydantic/pydantic",
        "versions": [{"label": "1.10", "tag": "v1.10.0"}, {"label": "2.x", "tag": "v2.0.0"}],
        "docs_dir": "docs",
        "history_file": "HISTORY.md",
        "migration_page": "migration.md",
        "api_source_dirs": ["pydantic"],
    }
