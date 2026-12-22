"""The gate recomputes hap.py's own recall and precision from summed counts."""

from __future__ import annotations

from evidence_atlas.s1 import gate
from evidence_atlas.s1.merge import merge_summaries

CSV = (
    "Type,Filter,TRUTH.TOTAL,TRUTH.TP,TRUTH.FN,QUERY.TOTAL,QUERY.FP,QUERY.UNK,FP.gt,FP.al,"
    "METRIC.Recall,METRIC.Precision\n"
    "INDEL,PASS,11256,11107,149,20691,58,9103,45,7,0.986763,0.9949950000000001\n"
    "SNP,PASS,71333,70922,411,87442,138,16332,52,5,0.994238,0.998059\n"
)


def test_metrics_match_happy_reported_values(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text(CSV)
    c = gate.happy_counts(p)
    m = gate.metrics(c["INDEL:PASS"])
    assert abs(m["recall"] - 0.986763) < 1e-6 and abs(m["precision"] - 0.994995) < 1e-6
    m = gate.metrics(c["SNP:PASS"])
    assert abs(m["recall"] - 0.994238) < 1e-6 and abs(m["precision"] - 0.998059) < 1e-6


def test_counts_sum_across_chromosomes(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text(CSV)
    c = gate.happy_counts(p)
    merged = merge_summaries([c, c])
    assert merged["SNP:PASS"]["TRUTH.TP"] == 2 * 70922
    assert gate.metrics(merged["SNP:PASS"]) == gate.metrics(c["SNP:PASS"])
