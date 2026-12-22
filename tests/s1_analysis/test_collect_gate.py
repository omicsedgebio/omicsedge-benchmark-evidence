"""Record validation and the section 8.1 reproduction gate."""

from __future__ import annotations

import pytest
from s1a_fixtures import CONFIG, make_summary, write_job

from evidence_atlas.s1_analysis import gate as gate_mod
from evidence_atlas.s1_analysis.collect import CollectError, collect, sha256_file


def _collect(paths, cfg):
    return collect(paths, cfg, sha256_file(CONFIG))


def test_collect_accepts_clean_records_and_lists_missing(tmp_path, cfg, hg002_ids):
    paths = [write_job(tmp_path, make_summary("HG002", sid)) for sid in hg002_ids[:3]]
    paths.append(write_job(tmp_path, make_summary("HG002", hg002_ids[3], status="FAILED: boom")))
    coll = _collect(paths, cfg)
    m = coll.manifest()
    assert m["passed"] == 3 and len(m["failed"]) == 1
    assert len(m["missing"]) == 190 - 4
    assert m["stop_rule_triggered"]  # 187/190 jobs missing or failed
    assert m["non_acgt_ref_removed"]["HG002"]["query"] == 3 * 2 + 2


def test_manifest_lists_engine_error_exclusions(tmp_path, cfg, hg002_ids):
    p = write_job(tmp_path, make_summary("HG002", hg002_ids[0], excluded={"chr6": "EXCLUDED_ENGINE_ERROR"}))
    m = _collect([p], cfg).manifest()
    assert m["contig_exclusions"] == [{"sample": "HG002", "submission_id": hg002_ids[0], "contig": "chr6",
                                       "reason": "EXCLUDED_ENGINE_ERROR", "engine": "hap.py",
                                       "truth": "v4.2.1", "error": "Error: ALT same as REF"}]
    assert "alt_equals_ref_removed" in m


@pytest.mark.parametrize("failed,triggered", [(19, False), (20, True)])
def test_stop_rule_is_more_than_ten_percent_of_190(tmp_path, cfg, failed, triggered):
    paths = []
    for sample in ("HG002", "HG003", "HG004"):
        for sid in sorted(s["submission_id"] for s in cfg["samples"][sample]["submissions"]):
            paths.append(write_job(tmp_path, make_summary(sample, sid)))
    for p in paths[:failed]:
        p.unlink()
    m = _collect(paths[failed:], cfg).manifest()
    assert m["planned_jobs"] == 190 and len(m["missing"]) == failed
    assert m["stop_rule_triggered"] is triggered


@pytest.mark.parametrize("bad", [
    {"mode": "dry-run"},
    {"contigs": ("chr1", "chr20")},
    {"contigs": ("chr1", "chrX")},
    {"config_sha": "0" * 64},
])
def test_collect_refuses_bad_records(tmp_path, cfg, hg002_ids, bad):
    p = write_job(tmp_path, make_summary("HG002", hg002_ids[0], **bad))
    with pytest.raises(CollectError):
        _collect([p], cfg)


def test_collect_refuses_mixed_runs_and_unplanned_jobs(tmp_path, cfg, hg002_ids):
    a = write_job(tmp_path / "a", make_summary("HG002", hg002_ids[0], run_id="1"))
    b = write_job(tmp_path / "b", make_summary("HG002", hg002_ids[1], run_id="2"))
    with pytest.raises(CollectError, match="more than one run"):
        _collect([a, b], cfg)
    c = write_job(tmp_path / "c", make_summary("HG002", "ES3XW"))  # excluded from HG002
    with pytest.raises(CollectError, match="not a planned"):
        _collect([c], cfg)


EXT_HEADER = "Type,Subtype,Subset,Filter,Genotype,METRIC.Recall,METRIC.Precision\n"


def _ext(path, snp=(0.99, 0.995), indel=(0.98, 0.99)):
    path.write_text(EXT_HEADER
                    + f"SNP,*,*,PASS,*,{snp[0]},{snp[1]}\nSNP,*,*,ALL,*,0.5,0.5\n"
                    + f"INDEL,*,*,PASS,*,{indel[0]},{indel[1]}\nINDEL,ti,*,PASS,*,0.1,0.1\n")
    return path


def _counts(recall, precision, total=100000):
    tp = round(recall * total)
    fn = total - tp
    qtp = tp
    fp = round(qtp / precision - qtp)
    return {"TRUTH.TOTAL": total, "TRUTH.TP": tp, "TRUTH.FN": fn, "QUERY.TOTAL": qtp + fp,
            "QUERY.FP": fp, "QUERY.UNK": 0, "FP.gt": 0, "FP.al": 0}


def test_challenge_row_selection(tmp_path):
    m = gate_mod.challenge_metrics(_ext(tmp_path / "x.csv"))
    assert m == {"SNP_recall": 0.99, "SNP_precision": 0.995, "INDEL_recall": 0.98, "INDEL_precision": 0.99}


def _gate_setup(tmp_path, cfg, offset_pp=0.0, outlier=None):
    paths, challenge = [], {"HG003": {}, "HG004": {}}
    for sample in ("HG003", "HG004"):
        ids = sorted(s["submission_id"] for s in cfg["samples"][sample]["submissions"])[:5]
        for sid in ids:
            shift = offset_pp / 100 + (0.05 if sid == outlier else 0.0)
            hc = {"v4.2.1": {"SNP:PASS": _counts(0.99 - shift, 0.995), "INDEL:PASS": _counts(0.98, 0.99)}}
            paths.append(write_job(tmp_path / "jobs", make_summary(sample, sid, happy_counts=hc)))
            challenge[sample][sid] = _ext(tmp_path / f"{sample}_{sid}.csv")
    return _collect(paths, cfg), challenge


def test_gate_passes_when_results_reproduce(tmp_path, cfg):
    coll, ch = _gate_setup(tmp_path, cfg)
    g = gate_mod.reproduction_gate(coll, ch)
    assert g["status"] == "GATE_PASS"
    assert g["gate"]["HG003"]["median_abs_diff_pp"]["SNP_recall"] < 0.01


def test_gate_fails_above_half_a_point_and_lists_outliers(tmp_path, cfg):
    coll, ch = _gate_setup(tmp_path, cfg, offset_pp=0.6)
    assert gate_mod.reproduction_gate(coll, ch)["status"] == "GATE_FAIL"
    first = sorted(s["submission_id"] for s in cfg["samples"]["HG003"]["submissions"])[0]
    coll, ch = _gate_setup(tmp_path / "o", cfg, outlier=first)
    g = gate_mod.reproduction_gate(coll, ch)
    assert g["status"] == "GATE_PASS"  # one outlier does not move the median
    assert g["gate"]["HG003"]["outliers_over_2pp"][0]["submission_id"] == first
