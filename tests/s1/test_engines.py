"""Offline tests for the aardvark adapter and allele-level engine comparison."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from evidence_atlas.s1 import engines as en
from evidence_atlas.s1 import verdict_flip as vf

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tHG002\n"


def labelled(path: Path, records, gz=True) -> Path:
    text = HEADER + "".join(
        f"chr1\t{pos}\t.\t{ref}\t{alt}\t.\t.\t.\tGT:BD:EA:OA:RI\t{gt}:{bd}:1:1:{i}\n"
        for i, (pos, ref, alt, gt, bd) in enumerate(records)
    )
    if gz:
        with gzip.open(path, "wt") as h:
            h.write(text)
    else:
        path.write_text(text)
    return path


HAPPY_HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tTRUTH\tQUERY\n"


def happy(path: Path, lines) -> Path:
    path.write_text(HAPPY_HEADER + "".join(lines))
    return path


def test_read_aardvark_sides_and_allele_keys(tmp_path):
    t = labelled(tmp_path / "truth.vcf.gz", [(100, "A", "G", "0/1", "TP"), (200, "C", "T", "1/1", "FN")])
    q = labelled(tmp_path / "query.vcf.gz", [(100, "A", "G", "0/1", "TP"), (300, "G", "C", "0/1", "FP")])
    run = en.read_aardvark(t, q, "aardvark")
    got = sorted((c.side, c.allele_key, c.raw_bd) for c in run.calls)
    assert got == [
        ("QUERY", "GRCh38|chr1|100|A|G", "TP"),
        ("QUERY", "GRCh38|chr1|300|G|C", "FP"),
        ("TRUTH", "GRCh38|chr1|100|A|G", "TP"),
        ("TRUTH", "GRCh38|chr1|200|C|T", "FN"),
    ]


def test_aardvark_unkeyable_entries_keep_reason(tmp_path):
    t = labelled(tmp_path / "t.vcf", [(100, "A", "*", "0/1", "TP")], gz=False)
    q = labelled(tmp_path / "q.vcf", [], gz=False)
    (call,) = en.read_aardvark(t, q, "a").calls
    assert call.allele_key is None and call.unresolved_reason == vf.SPANNING_ALT


def test_het_alt_expansion_and_engine_comparison(tmp_path):
    h = happy(tmp_path / "h.vcf", [
        "chr1\t100\t.\tA\tC,G\t.\tPASS\t.\tGT:BD:BK\t1/2:TP:gm\t1/2:TP:gm\n",
        "chr1\t200\t.\tC\tT\t.\tPASS\t.\tGT:BD:BK\t0/1:TP:gm\t0/1:TP:gm\n",
    ])
    hp, expanded = en.to_allele_level(vf.read_happy_vcf(h, "happy"))
    assert ("QUERY", "GRCh38|chr1|100|A|C") in expanded and ("QUERY", "GRCh38|chr1|200|C|T") not in expanded
    # aardvark scores the het-alt per allele: G is FP for the query, C is TP
    t = labelled(tmp_path / "t.vcf", [(100, "A", "C", "0/1", "TP"), (100, "A", "G", "0/1", "TP"),
                                      (200, "C", "T", "0/1", "TP")], gz=False)
    q = labelled(tmp_path / "q.vcf", [(100, "A", "C", "0/1", "TP"), (100, "A", "G", "0/1", "FP"),
                                      (200, "C", "T", "0/1", "FP")], gz=False)
    av = en.read_aardvark(t, q, "aardvark")
    regions = vf.Regions({"chr1": [(0, 1000)]})
    rows, _summary = vf.compare_runs(hp, av, regions, regions)
    breakdown = en.engine_flip_breakdown(rows, expanded)
    assert breakdown == {"flips_total": 2, "flips_on_expanded_het_alt": 1, "flips_excluding_expanded": 1}


def test_labelled_vcf_without_bd_fails_closed(tmp_path):
    p = tmp_path / "x.vcf"
    p.write_text(HEADER + "chr1\t1\t.\tA\tC\t.\t.\t.\tGT\t0/1\n")
    with pytest.raises(vf.VerdictFlipError, match="FORMAT lacks GT/BD"):
        en.read_aardvark(p, p, "x")
