"""Variant-type classes, the curation pool filter, the draw and H5 scoring."""

from __future__ import annotations

import csv
import json
from datetime import date

import pytest
from s1a_fixtures import write_rows

from evidence_atlas.s1_analysis import curation, rows


@pytest.mark.parametrize("key,expected", [
    ("GRCh38|chr1|10|A|G", ("SNV", "NA")),
    ("GRCh38|chr1|10|A|ACG", ("insertion", "1-5")),
    ("GRCh38|chr1|10|ACGTACGT|A", ("deletion", "6-15")),
    ("GRCh38|chr1|10|A|A" + "C" * 20, ("insertion", "16-49")),
    ("GRCh38|chr1|10|A|A" + "C" * 60, ("insertion", "50+")),
    ("GRCh38|chr1|10|AC|GT", ("complex", "NA")),
    ("GRCh38|chr1|10|A|C,T", ("complex", "NA")),
    ("GRCh38|chr1|10|C|AT", ("complex", "NA")),  # does not share the first base
])
def test_classify_key(key, expected):
    assert rows.classify_key(key) == expected


def _row(contig="chr1", start=100, status="FLIP", side="QUERY", region="SHARED", link="LINKED",
         a="FP", b="TP", key=None, comparison="truth:happy"):
    return {"comparison": comparison, "side": side, "allele_key": key or f"GRCh38|{contig}|{start + 1}|A|G",
            "link_state": link, "contig": contig, "start_0based": start, "end_0based": start + 1,
            "region_class": region, "verdict_a": a, "verdict_b": b, "raw_bd_a": a, "raw_bd_b": b,
            "status": status, "direction": f"{a}->{b}"}


def test_type_counts_use_the_protocol_denominator(tmp_path):
    p = tmp_path / "q1.tsv.gz"
    write_rows(p, [_row(), _row(status="STABLE", a="TP", b="TP"),
                   _row(region="OUTSIDE"), _row(link="ONLY_A", a="TP", b=""),
                   _row(a="UNK", b="TP", status="ASSESSMENT_CHANGE")])
    c = rows.type_counts(rows.read_rows(p), default_comparison="truth:happy")
    assert c["truth:happy"]["QUERY"]["classes"]["SNV|NA"] == {"flips": 1, "core_linked_events": 2}


def test_curation_pool_keeps_only_train_chromosomes_and_non_held_out(tmp_path):
    p = tmp_path / "flips.tsv.gz"
    write_rows(p, [_row("chr1"), _row("chr11"), _row("chr17"), _row("chr1", side="TRUTH"),
                   _row("chr2", comparison="engine:v4.2.1"), _row("chr3", region="B_ONLY_REGION")],
               comparison="truth:happy")
    train = {f"chr{i}" for i in range(1, 11)}
    kept = rows.curation_pool_rows(p, "AAAAA", train, held_out={"BBBBB"})
    assert [r["contig"] for r in kept] == ["chr1"]
    assert rows.curation_pool_rows(p, "BBBBB", train, held_out={"BBBBB"}) == []


def _pool(n=300):
    return [{"submission_id": f"S{i % 7}", "allele_key": f"GRCh38|chr{1 + i % 10}|{1000 + i}|A|G",
             "contig": f"chr{1 + i % 10}", "start_0based": str(999 + i), "end_0based": str(1000 + i),
             "verdict_a": "FP", "verdict_b": "TP", "raw_bd_a": "FP", "raw_bd_b": "TP",
             "direction": "FP->TP"} for i in range(n)]


def test_draw_is_deterministic_and_order_independent():
    a = curation.draw(_pool())
    b = curation.draw(list(reversed(_pool())))
    assert [c["row"]["allele_key"] for c in a] == [c["row"]["allele_key"] for c in b]
    assert len(a) == 200 and len({c["row"]["allele_key"] for c in a}) == 200
    assert 70 < sum(c["v421_is_X"] for c in a) < 130
    with pytest.raises(curation.CurationError):
        curation.draw(_pool(150))


def test_package_is_blinded_and_scores(tmp_path):
    m = curation.build_package(_pool(), tmp_path)
    sheet = list(csv.DictReader((tmp_path / "curation_sheet_first_pass.tsv").open(), delimiter="\t"))
    assert len(sheet) == 200
    text = (tmp_path / "curation_sheet_first_pass.tsv").read_text()
    assert "v4.2.1" not in text and "v5.0q" not in text and "->" not in text
    assert "submission" not in text and not any(f"S{i}\t" in text for i in range(7))
    rr = list(csv.DictReader((tmp_path / "curation_sheet_rereview.tsv").open(), delimiter="\t"))
    assert len(rr) == 40 and m["rereview_size"] == 40
    key = json.loads((tmp_path / "curation_key.SEALED.json").read_text())

    def label_supporting_v5(k):
        return "X" if k["X"] == "v5.0q" else "Y"

    first = {cid: label_supporting_v5(k) for cid, k in key["first_pass"].items()}
    first["C001"] = "unsure"
    second = {rid: label_supporting_v5(k) for rid, k in key["rereview"].items()}
    r = curation.score(first, second, key, date(2027, 1, 1), date(2027, 1, 20))
    assert r["supports_v5.0q"] == 199 and r["unsure"] == 1 and r["supported"]
    assert r["rereview"]["cases"] == 40
    with pytest.raises(curation.CurationError, match="14 days"):
        curation.score(first, second, key, date(2027, 1, 1), date(2027, 1, 10))
