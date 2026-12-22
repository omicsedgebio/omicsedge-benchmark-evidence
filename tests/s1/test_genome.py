"""Offline tests for the genome-wide S1 config and job plan."""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import pytest

from evidence_atlas.s1 import genome as gn

ROOT = Path(__file__).resolve().parents[2]
CFG = json.loads((ROOT / "config" / "s1" / "genome.json").read_text())


def test_config_is_reproducible_from_snapshot():
    import importlib.util

    spec = importlib.util.spec_from_file_location("bgc", ROOT / "scripts" / "s1" / "build_genome_config.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rebuilt = mod.build(mod.read_snapshot(), json.loads((ROOT / "config/s1/chr20_pilot.json").read_text()))
    assert rebuilt == CFG


def test_hg002_matches_pilot_pins_and_snapshot_has_all_files():
    pilot = {s["submission_id"]: s for s in json.loads((ROOT / "config/s1/chr20_pilot.json").read_text())["submissions"]}
    for s in CFG["samples"]["HG002"]["submissions"]:
        assert s == pilot[s["submission_id"]]
    with (ROOT / "data/s1/source/nist_submission_files.tsv").open() as h:
        rows = list(csv.DictReader(h, delimiter="\t"))
    assert len(rows) == 192 and all(len(r["sha256"]) == 64 for r in rows)


def test_dry_run_plan_is_chr20_only_four_jobs():
    jobs = gn.plan_jobs(CFG, "dry-run")
    assert [(j["sample"], j["submission_id"]) for j in jobs] == [
        ("HG002", "K33QJ"), ("HG003", "K33QJ"), ("HG004", "K33QJ"), ("HG002", "0GOOR")]
    assert gn.job_contigs(CFG, "dry-run") == ["chr20"]


def test_confirmatory_excludes_chr20_and_needs_frozen_stage():
    assert "chr20" not in CFG["contigs"] and len(CFG["contigs"]) == 21
    assert CFG["stage"] == "frozen" and len(gn.plan_jobs(CFG, "confirmatory")) == 190
    cfg = copy.deepcopy(CFG)
    cfg["stage"] = "pre-freeze"
    with pytest.raises(gn.GenomeConfigError, match="frozen"):
        gn.plan_jobs(cfg, "confirmatory")


def test_confirmatory_needs_every_pin():
    cfg = copy.deepcopy(CFG)
    cfg["stage"] = "frozen"
    assert gn.unpinned_inputs(cfg) == []
    assert len(gn.plan_jobs(cfg, "confirmatory")) == 190
    cfg["samples"]["HG003"]["truths"]["v4.2.1"]["vcf"]["sha256"] = None
    with pytest.raises(gn.GenomeConfigError, match="HG003.truths.v4.2.1.vcf"):
        gn.plan_jobs(cfg, "confirmatory")


def test_rules_reject_chr20_in_confirmatory_and_duplicate_ids():
    cfg = copy.deepcopy(CFG)
    cfg["contigs"].append("chr20")
    with pytest.raises(gn.GenomeConfigError, match="development chromosome"):
        gn.validate_genome_config(cfg, "dry-run")
    cfg = copy.deepcopy(CFG)
    cfg["samples"]["HG002"]["submissions"].append({"submission_id": "ES3XW", "sha256": "b" * 64})
    with pytest.raises(gn.GenomeConfigError):
        gn.validate_genome_config(cfg, "dry-run")


def test_challenge_results_pinned_for_every_job_submission():
    for sample, s in CFG["samples"].items():
        assert set(s["challenge_results"]) == {x["submission_id"] for x in s["submissions"]}
        assert all(len(v["sha256"]) == 64 and v["url"].endswith(f"_{sample}.extended.csv")
                   for v in s["challenge_results"].values())


def test_follow_up_ml_split_is_fixed_and_checked():
    ml = CFG["follow_up_ml"]
    assert ml["split"]["test"] == ["chr17", "chr18", "chr19", "chr21", "chr22"]
    assert len(ml["held_out_submissions"]["selected"]) == 12
    gn.validate_genome_config(CFG, "dry-run")
    cfg = copy.deepcopy(CFG)
    cfg["follow_up_ml"]["split"]["test"].append("chr1")
    with pytest.raises(gn.GenomeConfigError, match="partition"):
        gn.validate_genome_config(cfg, "dry-run")
    cfg = copy.deepcopy(CFG)
    cfg["follow_up_ml"]["held_out_submissions"]["selected"][0] = "ZZZZZ"
    with pytest.raises(gn.GenomeConfigError, match="seeded draw"):
        gn.validate_genome_config(cfg, "dry-run")


def test_held_out_submissions_exclude_pilot_callsets():
    held = CFG["follow_up_ml"]["held_out_submissions"]
    pilot = json.loads((ROOT / "config/s1/chr20_pilot.json").read_text())["selection"]["selected"]
    assert held["pool_excludes_pilot"] == sorted(pilot)
    assert not set(held["selected"]) & set(pilot)
