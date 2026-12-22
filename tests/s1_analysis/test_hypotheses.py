"""H2, H1, H3 on synthetic records with known answers; descriptive tables."""

from __future__ import annotations

import math

import pytest
from s1a_fixtures import CONFIG, comparison_block, make_summary, write_job

from evidence_atlas.s1_analysis import hypotheses as hyp
from evidence_atlas.s1_analysis.collect import collect, sha256_file
from evidence_atlas.s1_analysis.constants import CONTEXTS
from evidence_atlas.s1_analysis.descriptive import all_descriptive

BD = {"flips_total": 10, "flips_on_expanded_het_alt": 2, "flips_excluding_expanded": 8}


def _merged(q1_flips, n=100000, ctx_flips=0, h1=None, engine_flips=5, truth_al_flips=None):
    contexts = {c: (ctx_flips if c == "TANDEM_REPEAT" else 0, 1000) for c in CONTEXTS}
    tal = q1_flips if truth_al_flips is None else truth_al_flips
    return {
        "truth:happy": comparison_block(q=(q1_flips, n), contexts=contexts, h1=h1),
        "truth:happy_allele_level": comparison_block(q=(tal, n), breakdown=BD),
        "truth:aardvark": comparison_block(q=(q1_flips, n)),
        "engine:v4.2.1": comparison_block(q=(engine_flips, n), breakdown=BD),
        "engine:v5.0q": comparison_block(q=(engine_flips, n), breakdown=BD),
    }


def _pool(tmp_path, cfg, ids, **kw):
    paths = [write_job(tmp_path, make_summary("HG002", sid, merged=_merged(**kw))) for sid in ids]
    coll = collect(paths, cfg, sha256_file(CONFIG))
    return coll, hyp.confirmatory_pool(coll)


def test_h2_negative_when_rates_are_tiny(tmp_path, cfg, hg002_ids):
    _, pool = _pool(tmp_path, cfg, hg002_ids[:9], q1_flips=20)  # 0.02%
    r = hyp.h2(pool)
    assert r["median_rate"] == pytest.approx(0.0002)
    assert not r["supported"] and r["verdict"].startswith("NOT_SUPPORTED")


def test_h2_supported_by_overall_median(tmp_path, cfg, hg002_ids):
    _, pool = _pool(tmp_path, cfg, hg002_ids[:9], q1_flips=100)  # exactly 0.1%
    assert hyp.h2(pool)["supported"]


def test_h2_supported_by_one_context(tmp_path, cfg, hg002_ids):
    _, pool = _pool(tmp_path, cfg, hg002_ids[:9], q1_flips=20, ctx_flips=10)  # 1% in TR
    r = hyp.h2(pool)
    assert not r["overall_meets_threshold"] and r["contexts"]["TANDEM_REPEAT"]["meets_threshold"]
    assert r["supported"]


def test_h1_ratio_and_ci(tmp_path, cfg, hg002_ids):
    h1 = {"DIFFICULT": (50, 10000), "NON_DIFFICULT": (5, 50000)}  # ratio 50
    _, pool = _pool(tmp_path, cfg, hg002_ids[:9], q1_flips=55, h1=h1)
    r = hyp.h1(pool)
    assert r["pooled_ratio"] == pytest.approx(50.0)
    assert r["ci"]["lower"] == pytest.approx(50.0) and r["supported"]
    h1 = {"DIFFICULT": (2, 10000), "NON_DIFFICULT": (5, 50000)}  # ratio 2
    _, pool = _pool(tmp_path / "b", cfg, hg002_ids[:9], q1_flips=7, h1=h1)
    assert not hyp.h1(pool)["supported"]


def test_h1_unbounded_when_no_non_difficult_flips(tmp_path, cfg, hg002_ids):
    h1 = {"DIFFICULT": (5, 10000), "NON_DIFFICULT": (0, 50000)}
    _, pool = _pool(tmp_path, cfg, hg002_ids[:3], q1_flips=5, h1=h1)
    assert hyp.h1(pool)["pooled_ratio"] == math.inf


def test_h3_supported_when_engine_rate_is_lower(tmp_path, cfg, hg002_ids):
    ids = hg002_ids[:10]
    _, pool = _pool(tmp_path, cfg, ids, q1_flips=100, engine_flips=10)
    r = hyp.h3(pool)
    assert r["callsets_paired"] == 10
    assert r["p_one_sided_engine_less"] == pytest.approx(1 / 2 ** 10) and r["supported"]
    assert r["median_paired_ratio_engine_over_truth"] == pytest.approx(0.1)


def test_h3_not_supported_when_engine_rate_is_higher(tmp_path, cfg, hg002_ids):
    _, pool = _pool(tmp_path, cfg, hg002_ids[:10], q1_flips=10, engine_flips=40)
    r = hyp.h3(pool)
    assert not r["supported"] and r["median_paired_ratio_engine_over_truth"] == pytest.approx(4.0)
    s = hyp.h3_sensitivity_excluding_split_het_alt(pool)
    assert s["per_callset"][0]["engine"]["flips"] == 8


def test_descriptive_tables(tmp_path, cfg, hg002_ids):
    coll, _ = _pool(tmp_path, cfg, hg002_ids[:4], q1_flips=10)
    labels = {hg002_ids[0]: "ILLUMINA", hg002_ids[1]: "ILLUMINA"}
    d = all_descriptive(coll, labels)
    q1 = d["samples"]["HG002"]["comparisons"]["truth:happy"]
    assert q1["sides"]["QUERY"]["overall"]["pooled"]["flips"] == 40
    assert q1["unresolved_reasons"][0]["n"] == 12
    assert set(d["technology"]["groups"]) == {"ILLUMINA", "UNRESOLVED"}
    assert d["q5"]["pooled"]["A"]["QUERY:FP"]["FLIP_FROM_TP"] == 4
