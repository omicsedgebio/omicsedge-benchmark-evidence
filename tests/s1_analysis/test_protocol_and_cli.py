"""Constants match the frozen protocol; the CLI runs end to end; the lock
still verifies with the post-freeze analysis code present."""

from __future__ import annotations

import json
import subprocess
import sys

from s1a_fixtures import REPO, comparison_block, make_summary, write_rows

from evidence_atlas.s1_analysis import constants as K

PROTOCOL = (REPO / "docs/s1/protocol_v1.0.md").read_text()
SCRIPT = REPO / "scripts/s1_analysis/run_analysis.py"


def test_constants_appear_in_the_frozen_protocol():
    for text in ("median across callsets ≥ 0.1%", "per-context rate ≥ 1%", "Ratio ≥ 5",
                 "CI lower bound > 1", "B = 10 000", f"seed {K.BOOTSTRAP_SEED}", "p < 0.05",
                 "Lower bound > 50%", "simple random sample of 200", f"seed {K.CURATION_SEED}",
                 f"(40, seed {K.REREVIEW_SEED})", "at least 14 days", "≤ 0.5 percentage points",
                 "> 2 pp", "more than 10% of jobs", "1–5, 6–15, 16–49 bp",
                 "s1-gt-allele-exact/0.2.0", "s1-allele-level/0.1.0"):
        assert text in PROTOCOL, text
    assert K.BOOTSTRAP_B == 10_000 and K.CURATION_N == 200 and K.REREVIEW_N == 40


def test_lock_still_verifies_with_analysis_code_present():
    out = subprocess.run([sys.executable, str(REPO / "scripts/s1/freeze_s1_protocol.py"), "--check"],
                         capture_output=True, text=True, cwd=REPO)
    assert "S1_PROTOCOL_FROZEN" in out.stdout, out.stdout + out.stderr


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=REPO)


def test_gate_deviation_must_be_logged():
    sys.path.insert(0, str(SCRIPT.parent))
    import run_analysis

    assert not run_analysis.gate_deviation_logged("D99", PROTOCOL)
    fake = "## 13. Deviations\n| D9 | gate failed because x |\n\n## 14. Next\n"
    assert run_analysis.gate_deviation_logged("D9", fake)
    assert not run_analysis.gate_deviation_logged("D9", fake.replace("gate", "other"))


def test_cli_extract_and_analyze_refuses_without_gate(tmp_path, cfg, hg002_ids):
    job = tmp_path / "artifact"
    job.mkdir()
    sid = hg002_ids[0]
    merged = {c: comparison_block(breakdown={"flips_excluding_expanded": 1}) for c in (
        "truth:happy", "truth:happy_allele_level", "truth:aardvark", "engine:v4.2.1", "engine:v5.0q")}
    s = make_summary("HG002", sid, merged=merged)
    (job / "job_summary.json").write_text(json.dumps(s))
    write_rows(job / "q1_events.tsv.gz", [])
    write_rows(job / "engine_events.tsv.gz", [], comparison="engine:v4.2.1")
    write_rows(job / "flips.tsv.gz", [], comparison="truth:happy")
    r = _run("extract", "--job-dir", str(job), "--out-dir", str(tmp_path / "jobs"))
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "jobs/HG002" / sid / "curation_pool.json").exists()
    gate = tmp_path / "gate.json"
    gate.write_text(json.dumps({"status": "GATE_FAIL"}))
    r = _run("analyze", "--jobs-dir", str(tmp_path / "jobs"), "--gate", str(gate), "--out-dir", str(tmp_path / "o"))
    assert r.returncode == 3 and "REFUSED" in r.stdout
    gate.write_text(json.dumps({"status": "GATE_PASS"}))
    r = _run("analyze", "--jobs-dir", str(tmp_path / "jobs"), "--gate", str(gate), "--out-dir", str(tmp_path / "o"))
    assert r.returncode == 0, r.stdout + r.stderr
    h = json.loads((tmp_path / "o/hypotheses.json").read_text())
    assert h["pool"]["callsets"] == 1 and "H2" in h["hypotheses"]

