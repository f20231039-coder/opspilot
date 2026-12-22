"""Assemble the OpsPilot API for a Hugging Face Docker Space and upload it.

    uv run python scripts/deploy_space.py --space <user>/<space> [--repo-url https://github.com/...] [--dry-run]

Needs HF_TOKEN (a write token) in the environment or .env, and the Space's GOOGLE_API_KEY set as a
Space secret in its settings (never uploaded from here). Only what the API reads at runtime is copied:
the index, each tenant's documents, graph, change index, parsed pages and company database, and the tool
pins. Raw downloads, run history and audit logs stay local.
"""

import argparse
import os
import shutil
import tempfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
TENANT_FILES = ("api_changes.json", "chunks.parquet", "company.sqlite", "documents.parquet", "graph.json",
                "manifest.parquet", "parsed")


def assemble(out: Path, data_dir: Path, repo_url: str) -> None:
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy2(ROOT / name, out / name)
    for name in ("src", "configs"):
        shutil.copytree(ROOT / name, out / name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "deploy/huggingface/Dockerfile", out / "Dockerfile")
    card = (ROOT / "deploy/huggingface/README.md").read_text(encoding="utf-8")
    card = card.replace("REPO_URL", repo_url) if repo_url else card.replace("[OpsPilot](REPO_URL)", "OpsPilot")
    (out / "README.md").write_text(card, encoding="utf-8")
    (out / ".gitattributes").write_text("*.sqlite filter=lfs diff=lfs merge=lfs -text\n"
                                        "*.parquet filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    data = out / "data"
    shutil.copytree(data_dir / "qdrant", data / "qdrant", ignore=shutil.ignore_patterns(".lock"))
    shutil.copy2(data_dir / "tool_pins.json", data / "tool_pins.json")
    for tenant in ("tenant_a", "tenant_b"):
        for name in TENANT_FILES:
            src = data_dir / tenant / name
            dst = data / tenant / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if src.is_dir() else shutil.copy2)(src, dst)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--space", required=True, help="<user>/<space>")
    parser.add_argument("--repo-url", default="", help="the GitHub repository, linked from the Space page")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--dry-run", action="store_true", help="assemble into ./space-build and stop")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    if args.dry_run:
        out = ROOT / "space-build"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir()
        assemble(out, args.data_dir, args.repo_url)
        print(f"assembled in {out}")
        return
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is not set (a Hugging Face write token, in .env)")
    from huggingface_hub import HfApi

    api = HfApi(token=token)
    api.create_repo(args.space, repo_type="space", space_sdk="docker", exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        assemble(out, args.data_dir, args.repo_url)
        api.upload_folder(folder_path=out, repo_id=args.space, repo_type="space",
                          commit_message="Deploy OpsPilot API")
    print(f"uploaded: https://huggingface.co/spaces/{args.space}")


if __name__ == "__main__":
    main()
