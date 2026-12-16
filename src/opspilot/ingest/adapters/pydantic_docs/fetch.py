"""Shallow, sparse git clones of the docs at pinned tags (only docs/ and top-level files)."""

import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Checkout:
    path: Path
    commit: str
    committed_at: datetime


def _git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False,
                            encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise GitError(f"git {' '.join(args[:3])}...: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def describe(path: Path) -> Checkout:
    commit = _git("rev-parse", "HEAD", cwd=path)
    committed_at = datetime.fromisoformat(_git("log", "-1", "--format=%cI", cwd=path))
    return Checkout(path, commit, committed_at)


def clone_tag(repo: str, tag: str, dest: Path, *, docs_dir: str = "docs", refresh: bool = False) -> Checkout | None:
    """Clone `tag` into `dest`. Returns None when `dest` already holds a checkout (and not refresh)."""
    if (dest / ".git").exists() and not refresh:
        return None
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        _git("clone", "--quiet", "--depth", "1", "--branch", tag, "--filter=blob:none", "--sparse",
             "--config", "advice.detachedHead=false", repo, str(tmp))
        _git("sparse-checkout", "set", docs_dir, cwd=tmp)  # cone mode keeps top-level files (HISTORY.md)
    except GitError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    tmp.rename(dest)  # a checkout only appears once complete, so an interrupted run re-clones
    return describe(dest)
