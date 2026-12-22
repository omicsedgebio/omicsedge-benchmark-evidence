"""Merging per-chromosome summaries must equal comparing all rows together."""

from __future__ import annotations

import pytest

from evidence_atlas.s1 import contexts as cx
from evidence_atlas.s1 import merge as mg
from evidence_atlas.s1 import verdict_flip as vf
from tests.s1.test_verdict_flip import HET_TP, bed, rec, write

A_RECS = [
    (100, "A", "G", HET_TP, HET_TP), (200, "C", "T", None, ("0/1", "FP", ".")),
    (300, "G", "A", HET_TP, HET_TP), (400, "A", "C,*", None, ("1/2", "FP", ".")),
    (600, "C", "A", ("0/1", "FN", "."), None), (1500, "T", "C", None, ("0/1", "UNK", ".")),
]
B_RECS = [
    (100, "A", "G", HET_TP, HET_TP), (200, "C", "T", HET_TP, HET_TP),
    (300, "G", "A", None, ("0/1", "FP", ".")), (400, "A", "C,*", None, ("1/2", "FP", ".")),
    (600, "C", "A", ("0/1", "FN", "."), None), (1500, "T", "C", None, ("0/1", "FP", ".")),
]
CONTIGS = ("chr1", "chr2")


def recs(spec, contigs):
    return [rec(*r, contig=c) for c in contigs for r in spec]


def compare(tmp_path, contigs, tag):
    a = write(tmp_path / f"a.{tag}.vcf", recs(A_RECS, contigs))
    b = write(tmp_path / f"b.{tag}.vcf", recs(B_RECS, contigs))
    ra = vf.read_regions(bed(tmp_path / f"a.{tag}.bed", [(c, 0, 1000) for c in contigs]))
    rb = vf.read_regions(bed(tmp_path / f"b.{tag}.bed", [(c, 0, 2000) for c in contigs]))
    ctx = {"NON_DIFFICULT": vf.read_regions(bed(tmp_path / f"n.{tag}.bed", [(c, 0, 250) for c in contigs])),
           "TANDEM_REPEAT": vf.read_regions(bed(tmp_path / f"t.{tag}.bed", [(c, 250, 350) for c in contigs]))}
    rows, summary = vf.compare_runs(vf.read_happy_vcf(a, "v4"), vf.read_happy_vcf(b, "v5"), ra, rb)
    summary.pop("inputs")
    summary["contexts"] = cx.context_flip_rates(rows, ctx)
    return summary


def test_merge_of_per_contig_summaries_equals_joint_summary(tmp_path):
    joint = compare(tmp_path, CONTIGS, "joint")
    merged = mg.merge_summaries([compare(tmp_path, (c,), c) for c in CONTIGS])
    assert merged == joint
    assert merged["shared_region_flip_rate"]["QUERY"]["flips"] == 2 * compare(tmp_path, ("chr1",), "x")[
        "shared_region_flip_rate"]["QUERY"]["flips"]


def test_rates_are_recomputed_not_averaged():
    parts = [{"r": {"flips": 1, "core_linked_events": 10, "rate": 0.1}},
             {"r": {"flips": 0, "core_linked_events": 90, "rate": 0.0}}]
    assert mg.merge_summaries(parts)["r"] == {"flips": 1, "core_linked_events": 100, "rate": 0.01}


def test_parts_from_different_code_do_not_merge():
    with pytest.raises(mg.MergeError, match="tool_version"):
        mg.merge_summaries([{"tool_version": "0.4.0"}, {"tool_version": "0.5.0"}])
