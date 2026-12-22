"""Offline tests for the S1 chr20 pilot selection and input checks."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from evidence_atlas.s1 import pilot

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config" / "s1" / "chr20_pilot.json"


def _cfg():
    return json.loads(CONFIG.read_text())


def test_committed_config_is_valid_and_draw_reproduces():
    cfg = pilot.load_config(CONFIG)
    assert cfg["selection"]["selected"] == ["K33QJ", "Y8QR8", "8H0ZB", "32LOW"]
    assert len(cfg["submissions"]) == 64
    pool, dropped = pilot.dedupe_pool(cfg["submissions"])
    assert len(pool) == 63
    assert dropped == [{"kept": "ES3XW", "dropped": "J04SL", "sha256": dropped[0]["sha256"]}]


def test_committed_config_pins_v5_and_reference():
    cfg = _cfg()
    assert cfg["truths"]["v5.0q"]["vcf"]["md5"] == "c71acc71069bf7cd7f51eb8fb0c1a1ab"
    assert cfg["reference"]["fasta"]["md5"] == "3a3347eae0893f96ecf495d1c39e2284"
    assert cfg["contig"] == "chr20" and cfg["contig_length"] == 64444167
    for sub in cfg["submissions"]:
        assert sub["url"].endswith(f"/{sub['submission_id']}_HG002.vcf.gz")


def test_swapped_selection_is_rejected():
    cfg = _cfg()
    cfg["selection"]["selected"] = ["K33QJ", "Y8QR8", "8H0ZB", "0GOOR"]
    with pytest.raises(pilot.PilotConfigError, match="seeded draw"):
        pilot.validate_config(cfg)


@pytest.mark.parametrize(
    "mutate, needle",
    [
        (lambda c: c.update(contig="chr1"), "chr20 only"),
        (lambda c: c.update(stage="CONFIRMATORY"), "DEVELOPMENT_PILOT"),
        (lambda c: c["selection"].update(performance_consulted=True), "performance_consulted"),
        (lambda c: c["selection"].update(duplicates=[]), "duplicates"),
        (lambda c: c["comparison"].update(b="v9"), "comparison.b"),
        (lambda c: c["submissions"][0].update(sha256="abc"), "sha256"),
    ],
)
def test_bad_configs_are_rejected(mutate, needle):
    cfg = copy.deepcopy(_cfg())
    mutate(cfg)
    with pytest.raises(pilot.PilotConfigError, match=needle):
        pilot.validate_config(cfg)


def test_dedupe_keeps_first_sorted_id():
    subs = [
        {"submission_id": "B", "sha256": "x"},
        {"submission_id": "A", "sha256": "x"},
        {"submission_id": "C", "sha256": "y"},
    ]
    pool, dropped = pilot.dedupe_pool(subs)
    assert [s["submission_id"] for s in pool] == ["A", "C"]
    assert dropped == [{"kept": "A", "dropped": "B", "sha256": "x"}]


def test_draw_is_order_independent():
    assert pilot.draw(["c", "a", "b", "d"], 7, 2) == pilot.draw(["d", "b", "a", "c"], 7, 2)


def test_check_digest(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(b"abc")
    sha = hashlib.sha256(b"abc").hexdigest()
    md5 = hashlib.md5(b"abc").hexdigest()
    assert pilot.check_digest(f, md5=md5, sha256=sha) == {"sha256": sha, "md5": md5}
    with pytest.raises(pilot.PilotConfigError, match="md5"):
        pilot.check_digest(f, md5="0" * 32)
    with pytest.raises(pilot.PilotConfigError, match="sha256"):
        pilot.check_digest(f, sha256="0" * 64)


def test_parse_sidecar():
    h = "A" * 64
    assert pilot.parse_sidecar(h + "  name.vcf.gz\n") == "a" * 64
    with pytest.raises(pilot.PilotConfigError):
        pilot.parse_sidecar("not-a-hash")
    with pytest.raises(pilot.PilotConfigError):
        pilot.parse_sidecar("")


HEADER = "##fileformat=VCFv4.2\n{contigs}#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tHG002\n"


@pytest.mark.parametrize(
    "contigs, reason",
    [
        ("##contig=<ID=chr20,length=64444167>\n", "ELIGIBLE"),
        ("##contig=<ID=chr20>\n", "ELIGIBLE"),
        ("##contig=<ID=20,length=64444167>\n", "EXCLUDED_CONTIG_NAMING"),
        ("##contig=<ID=chr1,length=248956422>\n", "EXCLUDED_CONTIG_MISSING"),
        ("##contig=<ID=chr20,length=63025520>\n", "EXCLUDED_CONTIG_LENGTH_MISMATCH"),
    ],
)
def test_header_check(contigs, reason):
    result = pilot.check_vcf_header(HEADER.format(contigs=contigs), "chr20", 64444167)
    assert result.reason == reason
    assert result.eligible is (reason == "ELIGIBLE")


def test_header_without_chrom_line_is_unreadable():
    result = pilot.check_vcf_header("##contig=<ID=chr20,length=64444167>\n", "chr20", 64444167)
    assert result.reason == "EXCLUDED_UNREADABLE_HEADER"


def test_runner_refuses_outside_github_hosted_runner(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("RUNNER_ENVIRONMENT", raising=False)
    spec = importlib.util.spec_from_file_location("run_chr20_pilot", ROOT / "scripts" / "s1" / "run_chr20_pilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--work-dir", str(tmp_path / "w"), "--out-dir", str(tmp_path / "o")]) == 2
    assert "REFUSED" in capsys.readouterr().err
    assert not (tmp_path / "w").exists() and not (tmp_path / "o").exists()


def test_every_truth_and_reference_file_is_pinned():
    cfg = _cfg()
    specs = [cfg["reference"][k] for k in ("fasta", "fai", "gzi")]
    specs += [t[k] for t in cfg["truths"].values() for k in ("vcf", "tbi", "bed")]
    for spec in specs:
        assert spec.get("md5") or len(spec.get("sha256") or "") == 64, spec["url"]
