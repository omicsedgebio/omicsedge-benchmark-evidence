#!/usr/bin/env python3
"""Build and check the provenance record for archiving one M1A pilot run.

The M1A workflow uploads its compact metadata as a GitHub Actions artifact,
which GitHub deletes after 14 days. This script is run by the
``m1a_archive`` workflow (never on a laptop) to turn one finished run into a
durable record. It refuses to write anything unless the run is acceptable:

- the source run is the M1A workflow, started by hand (workflow_dispatch) on
  ``main``, and it succeeded;
- the artifact belongs to that run and has not expired;
- the downloaded zip's sha256 equals the digest GitHub recorded at upload;
- every archived file is JSON, JSONL or TSV (metadata only).

Inputs are the JSON that the GitHub REST API returns for the run and for the
artifact, saved to files, so the checks can be tested offline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "omicsedge-m1a-archive-provenance/0.1.0"
M1A_WORKFLOW_PATH = ".github/workflows/m1a_catalog_discovery.yml"
ALLOWED_SUFFIXES = {".json", ".jsonl", ".tsv"}


class ArchiveError(ValueError):
    """The run or artifact must not be archived."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_run(run: dict[str, Any]) -> None:
    problems = []
    if run.get("path") != M1A_WORKFLOW_PATH:
        problems.append(f"workflow is {run.get('path')!r}, not {M1A_WORKFLOW_PATH}")
    if run.get("event") != "workflow_dispatch":
        problems.append(f"event is {run.get('event')!r}, not workflow_dispatch")
    if run.get("head_branch") != "main":
        problems.append(f"branch is {run.get('head_branch')!r}, not main")
    if run.get("conclusion") != "success":
        problems.append(f"conclusion is {run.get('conclusion')!r}, not success")
    sha = str(run.get("head_sha", ""))
    if len(sha) != 40:
        problems.append("head_sha is not a full 40-character SHA")
    if problems:
        raise ArchiveError("source run rejected: " + "; ".join(problems))


def check_artifact(artifact: dict[str, Any], run: dict[str, Any], zip_sha256: str) -> None:
    problems = []
    if artifact.get("expired"):
        problems.append("artifact has expired")
    if artifact.get("workflow_run", {}).get("id") != run.get("id"):
        problems.append("artifact does not belong to the source run")
    expected = f"sha256:{zip_sha256}"
    if artifact.get("digest") != expected:
        problems.append(f"zip digest {expected} != recorded {artifact.get('digest')!r}")
    if problems:
        raise ArchiveError("artifact rejected: " + "; ".join(problems))


def list_files(extract_dir: Path) -> list[dict[str, Any]]:
    files = sorted(p for p in extract_dir.rglob("*") if p.is_file())
    if not files:
        raise ArchiveError("artifact is empty")
    out = []
    for path in files:
        rel = path.relative_to(extract_dir).as_posix()
        if path.suffix.lower() not in ALLOWED_SUFFIXES:
            raise ArchiveError(f"non-metadata file in artifact: {rel}")
        out.append({"path": rel, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return out


def build_provenance(
    run: dict[str, Any],
    artifact: dict[str, Any],
    *,
    zip_name: str,
    zip_sha256: str,
    files: list[dict[str, Any]],
    workflow_blob_sha: str,
    repository: str,
    archive_run_id: str,
    archived_at: str,
) -> dict[str, Any]:
    check_run(run)
    check_artifact(artifact, run, zip_sha256)
    return {
        "schema": SCHEMA,
        "status": "M1A_PILOT_ARCHIVE",
        "statement": (
            "Metadata-only M1A catalog pilot. Not Evidence Atlas evidence and not "
            "a registry release. No sequencing payloads."
        ),
        "repository": repository,
        "source_run": {
            "id": run["id"],
            "attempt": run.get("run_attempt"),
            "url": run.get("html_url"),
            "event": run["event"],
            "branch": run["head_branch"],
            "commit": run["head_sha"],
            "workflow_path": run["path"],
            "workflow_blob_sha": workflow_blob_sha,
            "started_at": run.get("run_started_at"),
            "updated_at": run.get("updated_at"),
        },
        "artifact": {
            "id": artifact["id"],
            "name": artifact["name"],
            "size_in_bytes": artifact.get("size_in_bytes"),
            "github_digest": artifact["digest"],
            "expires_at": artifact.get("expires_at"),
            "zip_file": zip_name,
            "zip_sha256": zip_sha256,
        },
        "files": files,
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "archive": {"run_id": archive_run_id, "archived_at": archived_at},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-json", type=Path, required=True)
    parser.add_argument("--artifact-json", type=Path, required=True)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--extract-dir", type=Path, required=True)
    parser.add_argument("--workflow-blob-sha", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--archive-run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        record = build_provenance(
            json.loads(args.run_json.read_text()),
            json.loads(args.artifact_json.read_text()),
            zip_name=args.zip.name,
            zip_sha256=sha256_file(args.zip),
            files=list_files(args.extract_dir),
            workflow_blob_sha=args.workflow_blob_sha,
            repository=args.repository,
            archive_run_id=args.archive_run_id,
            archived_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    except ArchiveError as exc:
        print(f"M1A_ARCHIVE_REJECTED: {exc}", file=sys.stderr)
        return 2
    args.out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(f"M1A_ARCHIVE_PROVENANCE_PASS files={record['file_count']} bytes={record['total_bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
