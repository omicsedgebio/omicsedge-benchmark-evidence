"""Offline tests for the M1A archive provenance checks (synthetic inputs only)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "atlas" / "m1a_archive_provenance.py"
_spec = importlib.util.spec_from_file_location("m1a_archive_provenance", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

SHA = "a" * 40


def _run(**over):
    run = {
        "id": 111,
        "run_attempt": 1,
        "html_url": "https://example.invalid/run/111",
        "event": "workflow_dispatch",
        "head_branch": "main",
        "head_sha": SHA,
        "path": mod.M1A_WORKFLOW_PATH,
        "conclusion": "success",
        "run_started_at": "2026-12-22T00:00:00Z",
        "updated_at": "2026-12-22T00:01:00Z",
    }
    run.update(over)
    return run


def _artifact(zip_sha, **over):
    art = {
        "id": 222,
        "name": "m1a-canonical-catalog-pilot-111-1",
        "size_in_bytes": 10,
        "digest": f"sha256:{zip_sha}",
        "expired": False,
        "expires_at": "2027-01-05T00:00:00Z",
        "workflow_run": {"id": 111},
    }
    art.update(over)
    return art


def _build(run, artifact, zip_sha, files=None):
    return mod.build_provenance(
        run,
        artifact,
        zip_name="a.zip",
        zip_sha256=zip_sha,
        files=files or [{"path": "x.json", "bytes": 2, "sha256": "b" * 64}],
        workflow_blob_sha="c" * 40,
        repository="owner/repo",
        archive_run_id="333",
        archived_at="2026-12-22T01:00:00Z",
    )


def test_accepts_good_run():
    rec = _build(_run(), _artifact("d" * 64), "d" * 64)
    assert rec["status"] == "M1A_PILOT_ARCHIVE"
    assert rec["source_run"]["commit"] == SHA
    assert rec["artifact"]["zip_sha256"] == "d" * 64
    assert rec["file_count"] == 1 and rec["total_bytes"] == 2
    assert "not a registry release" in rec["statement"]


@pytest.mark.parametrize(
    "over, needle",
    [
        ({"conclusion": "failure"}, "conclusion"),
        ({"event": "push"}, "event"),
        ({"head_branch": "feature"}, "branch"),
        ({"path": ".github/workflows/other.yml"}, "workflow"),
        ({"head_sha": "abc"}, "40-character"),
    ],
)
def test_rejects_bad_run(over, needle):
    with pytest.raises(mod.ArchiveError, match=needle):
        _build(_run(**over), _artifact("d" * 64), "d" * 64)


def test_rejects_digest_mismatch():
    with pytest.raises(mod.ArchiveError, match="digest"):
        _build(_run(), _artifact("d" * 64), "e" * 64)


def test_rejects_artifact_from_other_run():
    with pytest.raises(mod.ArchiveError, match="does not belong"):
        _build(_run(), _artifact("d" * 64, workflow_run={"id": 999}), "d" * 64)


def test_rejects_expired_artifact():
    with pytest.raises(mod.ArchiveError, match="expired"):
        _build(_run(), _artifact("d" * 64, expired=True), "d" * 64)


def test_list_files_hashes_and_rejects_payloads(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.tsv").write_text("x\ty\n")
    files = mod.list_files(tmp_path)
    assert files == [
        {"path": "sub/a.tsv", "bytes": 4, "sha256": hashlib.sha256(b"x\ty\n").hexdigest()}
    ]
    (tmp_path / "reads.fastq").write_text("@r\n")
    with pytest.raises(mod.ArchiveError, match="non-metadata"):
        mod.list_files(tmp_path)


def test_list_files_rejects_empty(tmp_path):
    with pytest.raises(mod.ArchiveError, match="empty"):
        mod.list_files(tmp_path)


def test_cli_end_to_end(tmp_path):
    extract = tmp_path / "extract"
    extract.mkdir()
    (extract / "m.json").write_text("{}")
    zpath = tmp_path / "artifact.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(extract / "m.json", "m.json")
    zsha = mod.sha256_file(zpath)
    (tmp_path / "run.json").write_text(json.dumps(_run()))
    (tmp_path / "art.json").write_text(json.dumps(_artifact(zsha)))
    out = tmp_path / "prov.json"
    args = [
        "--run-json", str(tmp_path / "run.json"),
        "--artifact-json", str(tmp_path / "art.json"),
        "--zip", str(zpath),
        "--extract-dir", str(extract),
        "--workflow-blob-sha", "c" * 40,
        "--repository", "owner/repo",
        "--archive-run-id", "333",
        "--out", str(out),
    ]
    assert mod.main(args) == 0
    rec = json.loads(out.read_text())
    assert rec["files"][0]["path"] == "m.json"
    (tmp_path / "art.json").write_text(json.dumps(_artifact("0" * 64)))
    assert mod.main(args) == 2
