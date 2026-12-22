"""Offline tests for the genome-wide job runner's own helpers."""

from __future__ import annotations

import gzip
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    sys.path.insert(0, str(ROOT / "scripts" / "s1"))
    spec = importlib.util.spec_from_file_location("run_s1_job", ROOT / "scripts" / "s1" / "run_s1_job.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_refuses_off_runner(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    job = load()
    rc = job.main(["--mode", "dry-run", "--sample", "HG002", "--submission", "K33QJ",
                   "--work-dir", str(tmp_path / "w"), "--out-dir", str(tmp_path / "o")])
    assert rc == 2 and not (tmp_path / "o").exists()


def test_split_bed_one_pass(tmp_path):
    job = load()
    src = tmp_path / "a.bed.gz"
    with gzip.open(src, "wt") as h:
        h.write("chr1\t0\t10\nchr2\t5\t9\nchr20\t1\t2\nchr1\t20\t30\n")
    parts = job.split_bed(src, tmp_path / "s", ["chr1", "chr20"], gz=True)
    assert parts["chr1"].read_text() == "chr1\t0\t10\nchr1\t20\t30\n"
    assert parts["chr20"].read_text() == "chr20\t1\t2\n"
    assert not (tmp_path / "s" / "chr2.bed").exists()


def test_row_sink_writes_header_and_extra_column(tmp_path):
    job = load()
    sink = job.RowSink(tmp_path / "f.tsv.gz", extra=("comparison",))
    row = {c: c.upper() for c in job.OUTPUT_COLUMNS}
    sink.write([row, row], comparison="engine:v4.2.1")
    sink.close()
    lines = gzip.open(tmp_path / "f.tsv.gz", "rt").read().splitlines()
    assert lines[0].split("\t")[:2] == ["comparison", "side"]
    assert len(lines) == 3 and lines[1].startswith("engine:v4.2.1\tSIDE") and sink.n == 2


def load_freeze():
    spec = importlib.util.spec_from_file_location("fz", ROOT / "scripts" / "s1" / "freeze_s1_protocol.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_s1_protocol_is_frozen_and_lock_verifies():
    fz = load_freeze()
    assert fz.check() == []
    lock = (ROOT / fz.LOCK).read_text()
    assert "status=FROZEN_S1_PROTOCOL" in lock and "docs/s1/protocol_v1.0.md_sha256=" in lock


def test_write_refused_unless_stage_frozen(tmp_path, monkeypatch):
    fz = load_freeze()
    (tmp_path / "config/s1").mkdir(parents=True)
    (tmp_path / "config/s1/genome.json").write_text('{"stage": "pre-freeze"}')
    monkeypatch.setattr(fz, "REPO_ROOT", tmp_path)
    assert fz.main(["--write", "--approved-by", "x", "--date", "2026-12-22"]) == 2
    assert not (tmp_path / fz.LOCK).exists()


def test_lock_detects_change_and_addition(tmp_path):
    fz = load_freeze()
    (tmp_path / "docs/s1").mkdir(parents=True)
    (tmp_path / "scripts/s1").mkdir(parents=True)
    (tmp_path / "docs/s1/protocol.md").write_text("v1\n")
    (tmp_path / "scripts/s1/a.py").write_text("x = 1\n")
    (tmp_path / fz.LOCK).write_text(fz.render(tmp_path, "owner", "2026-12-22"))
    assert fz.check(tmp_path) == []
    (tmp_path / "docs/s1/protocol.md").write_text("v2\n")
    (tmp_path / "scripts/s1/b.py").write_text("y = 2\n")
    assert fz.check(tmp_path) == ["scripts/s1/b.py: added after the freeze",
                                  "docs/s1/protocol.md: changed after the freeze"]


def test_record_filter_rules_d6_d9():
    job = load()

    def line(ref, alt):
        return f"chr1\t10\t.\t{ref}\t{alt}\t.\tPASS\t.\n"

    assert job.record_problem(line("A", "G")) is None
    assert job.record_problem(line("ACGT", "A")) is None
    assert job.record_problem(line("acg", "T,ACG")) == "alt_equals_ref"
    assert job.record_problem(line("R", "A")) == "non_acgt_ref"
    assert job.record_problem(line("N", "N")) == "non_acgt_ref"  # counted once, first rule
    assert job.record_problem(line("C", "C")) == "alt_equals_ref"
    assert job.record_problem(line("C", "T,C")) == "alt_equals_ref"
    assert job.record_problem(line("C", "CT,<DEL>")) is None
    assert job.record_problem(line("C", "*")) is None


def test_engine_error_excludes_only_that_chromosome(tmp_path):
    job = load()
    log = tmp_path / "x.stderr.log"
    log.write_text("WARNING something\nERROR Error running rtg tools / vcfeval. / Error: ALT same as REF\n"
                   "ERROR   File hap.py line 1\n")
    cdir = tmp_path / "contig"
    cdir.mkdir()
    r = job.engine_error("chr6", "hap.py", "v4.2.1", log, {"query": 0}, {"query": 1}, cdir)
    assert r["status"] == "EXCLUDED_ENGINE_ERROR" and r["engine"] == "hap.py"
    assert "ALT same as REF" in r["error"] and not cdir.exists()
    assert r["alt_equals_ref_removed"] == {"query": 1}
    r = job.engine_error("chr6", "aardvark", "v5.0q", tmp_path / "missing.log", {}, {}, tmp_path / "none")
    assert r["error"] == "(no stderr)"


def test_engine_errors_everywhere_fail_the_job():
    job = load()
    assert job.job_status(["chr1"], {"chr6": "EXCLUDED_ENGINE_ERROR"}) == "S1_JOB_PASS"
    assert job.job_status([], {"chr1": "EXCLUDED_CONTIG_NAMING"}) == "S1_JOB_EXCLUDED_ALL_CONTIGS"
    assert job.job_status([], {"chr1": "EXCLUDED_ENGINE_ERROR"}).startswith("FAILED")
