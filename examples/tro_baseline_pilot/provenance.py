"""Freeze only research-relevant sources and the candidate manuscript."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
import zipfile

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]


def git(*args: str) -> str:
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def freeze(output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    manuscript = ROOT / "docs/cys/MRBTP.pdf"
    reader = PdfReader(manuscript)
    files = {manuscript, ROOT / "pyproject.toml", ROOT / "requirements.txt"}
    for folder in ("core/btp", "core/behavior_tree", "core/utils", "core/agents",
                   "core/envs/gridenv/minigrid", "app", "examples/concurrency_discrimination",
                   "examples/paper_reproduction/repro/legacy_runtime"):
        files.update((ROOT / folder).rglob("*.py"))
    for path in ("examples/paper_reproduction/repro/btp_adapter.py",
                 "examples/paper_reproduction/repro/core.py",
                 "docs/cys/TRO_EXTENSION_REASSESSMENT_20261109.md",
                 "docs/cys/MRBTP_CONCURRENCY_DISCRIMINATION_20261109.md"):
        if (ROOT / path).is_file():
            files.add(ROOT / path)
    hashes = {}
    with zipfile.ZipFile(output / "candidate_sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            payload = path.read_bytes()
            relative = str(path.relative_to(ROOT))
            hashes[relative] = hashlib.sha256(payload).hexdigest()
            archive.writestr(relative, payload)
    pages = [p.extract_text() or "" for p in reader.pages]
    with (output / "candidate_paper_text.txt").open("x", encoding="utf-8") as handle:
        handle.write("\n\n".join(f"=== PDF PAGE {i + 1} ===\n{text}" for i, text in enumerate(pages)))
    metadata = dict(
        created_utc=datetime.now(timezone.utc).isoformat(), root=str(ROOT), head=git("rev-parse", "HEAD"),
        status=git("status", "--short"), python=platform.python_version(),
        packages={k: importlib.metadata.version(k) for k in ("py_trees", "pypdf")},
        manuscript=dict(path=str(manuscript.relative_to(ROOT)), pages=len(pages),
                        sha256=hashes[str(manuscript.relative_to(ROOT))],
                        metadata={str(k): str(v) for k, v in (reader.metadata or {}).items()},
                        arxiv_v1_marker="arXiv:2502.18072v1" in pages[0],
                        actual_submission_identity="unconfirmed",
                        submission_code_commit="unconfirmed"),
        file_sha256=hashes, archive_sha256=hashlib.sha256((output / "candidate_sources.zip").read_bytes()).hexdigest(),
        scope="selected sources including local ignored adapters; not entire repo or authenticated AAAI submission",
    )
    with (output / "metadata.json").open("x", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output directory exists; choose a new path")
    result = freeze(args.out)
    print(json.dumps(dict(head=result["head"], files=len(result["file_sha256"]),
                         manuscript=result["manuscript"], output=str(args.out)), indent=2))


if __name__ == "__main__":
    main()
