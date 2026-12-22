"""Tests for the S1 verdict-flip tool. SYNTHETIC hap.py-style data only."""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evidence_atlas.s1 import verdict_flip as vf

REPO_ROOT = Path(__file__).resolve().parents[2]
HEADER = (
    "##fileformat=VCFv4.2\n"
    "##FORMAT=<ID=GT,Number=1,Type=String,Description=\"Genotype\">\n"
    "##FORMAT=<ID=BD,Number=1,Type=String,Description=\"Decision\">\n"
    "##FORMAT=<ID=BK,Number=1,Type=String,Description=\"Match kind\">\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tTRUTH\tQUERY\n"
)


def rec(pos, ref, alt, truth, query, contig="chr1"):
    """truth/query are (GT, BD, BK) tuples, or None for 'no call on this side'."""
    def sample(s):
        return ".:.:." if s is None else ":".join(s)
    return f"{contig}\t{pos}\t.\t{ref}\t{alt}\t.\tPASS\t.\tGT:BD:BK\t{sample(truth)}\t{sample(query)}\n"


def write(path: Path, records: list[str], header: str = HEADER, gz: bool = False) -> Path:
    text = header + "".join(records)
    if gz:
        with gzip.open(path, "wt", encoding="utf-8") as h:
            h.write(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def bed(path: Path, rows: list[tuple[str, int, int]]) -> Path:
    path.write_text("".join(f"{c}\t{s}\t{e}\n" for c, s, e in rows), encoding="utf-8")
    return path


HET_TP = ("0/1", "TP", "gm")


@pytest.fixture()
def scenario(tmp_path):
    """A = older truth (regions chr1:0-1000); B = newer truth (chr1:0-2000)."""
    a = write(tmp_path / "a.vcf", [
        rec(100, "A", "G", HET_TP, HET_TP),                                   # stable TP
        rec(200, "C", "T", None, ("0/1", "FP", ".")),                         # FP in A
        rec(300, "G", "A", HET_TP, HET_TP),                                   # TP in A
        rec(400, "A", "C,*", None, ("1/2", "FP", ".")),                       # het with '*' allele
        rec(450, "A", "C,G", None, ("1/2", "FP", ".")),                       # het-alt, stable FP
        rec(500, "T", "G", None, ("0/1", "XYZ", ".")),                        # unknown decision
        rec(600, "C", "A", ("0/1", "FN", "."), None),                         # FN both
        rec(999, "ACGT", "A", None, ("0/1", "FP", ".")),                      # straddles A boundary
        rec(1500, "T", "C", None, ("0/1", "UNK", ".")),                       # outside A regions
    ])
    b = write(tmp_path / "b.vcf", [
        rec(100, "A", "G", HET_TP, HET_TP),
        rec(200, "C", "T", HET_TP, HET_TP),                                   # truth gained -> TP
        rec(300, "G", "A", None, ("0/1", "FP", ".")),                         # truth removed -> FP
        rec(400, "A", "C,*", None, ("1/2", "FP", ".")),
        rec(450, "A", "G,C", None, ("2/1", "FP", ".")),                       # same alleles, other order
        rec(500, "T", "G", None, ("0/1", "XYZ", ".")),
        rec(600, "C", "A", ("0/1", "FN", "."), None),
        rec(999, "ACGT", "A", None, ("0/1", "FP", ".")),
        rec(1500, "T", "C", None, ("0/1", "FP", ".")),                        # newly assessed
    ])
    regions_a = vf.read_regions(bed(tmp_path / "a.bed", [("chr1", 0, 1000)]))
    regions_b = vf.read_regions(bed(tmp_path / "b.bed", [("chr1", 0, 2000)]))
    run_a = vf.read_happy_vcf(a, "v4")
    run_b = vf.read_happy_vcf(b, "v5")
    rows, summary = vf.compare_runs(run_a, run_b, regions_a, regions_b)
    return rows, summary, a, b, tmp_path


def find(rows, side, pos=None, link=None):
    out = [r for r in rows if r["side"] == side
           and (pos is None or str(r["allele_key"]).split("|")[2:3] == [str(pos)])
           and (link is None or r["link_state"] == link)]
    return out


def test_stable_tp_both_sides(scenario):
    rows, *_ = scenario
    for side in ("TRUTH", "QUERY"):
        (r,) = find(rows, side, 100)
        assert (r["link_state"], r["status"], r["region_class"]) == ("LINKED", "STABLE", "SHARED")


def test_query_flips_when_truth_changes(scenario):
    rows, *_ = scenario
    (gained,) = find(rows, "QUERY", 200)
    (lost,) = find(rows, "QUERY", 300)
    assert (gained["status"], gained["direction"]) == ("FLIP", "FP->TP")
    assert (lost["status"], lost["direction"]) == ("FLIP", "TP->FP")


def test_truth_side_changes_are_not_flips(scenario):
    rows, *_ = scenario
    (added,) = find(rows, "TRUTH", 200)
    (removed,) = find(rows, "TRUTH", 300)
    assert added["link_state"] == "ONLY_B" and added["status"] == "NOT_COMPARABLE"
    assert removed["link_state"] == "ONLY_A" and removed["status"] == "NOT_COMPARABLE"


def test_region_expansion_is_assessment_change_not_flip(scenario):
    rows, *_ = scenario
    (r,) = find(rows, "QUERY", 1500)
    assert r["region_class"] == "B_ONLY_REGION"
    assert r["status"] == "ASSESSMENT_CHANGE" and r["direction"] == ""


def test_boundary_straddling_event_is_border(scenario):
    rows, *_ = scenario
    (r,) = find(rows, "QUERY", 999)
    assert r["region_class"] == "BORDER"


def test_spanning_allele_het_is_unresolved_not_linked(scenario):
    rows, *_ = scenario
    unresolved = [r for r in rows if r["link_state"] == "UNRESOLVED"]
    assert len(unresolved) == 2  # one from each run, never linked
    assert all(r["allele_key"] == "" and r["status"] == "NOT_COMPARABLE" for r in unresolved)


def test_het_alt_links_by_sorted_allele_pair(scenario):
    rows, *_ = scenario
    (r,) = find(rows, "QUERY", 450)
    # ALT order and GT index order differ between the runs; the key uses sequences
    assert r["allele_key"] == "GRCh38|chr1|450|A|C,G"
    assert (r["link_state"], r["status"], r["verdict_a"], r["verdict_b"]) == ("LINKED", "STABLE", "FP", "FP")


def test_unknown_decision_maps_to_other_and_is_excluded_from_rate(scenario):
    rows, summary, *_ = scenario
    (r,) = find(rows, "QUERY", 500)
    assert (r["verdict_a"], r["verdict_b"], r["raw_bd_a"]) == ("OTHER", "OTHER", "XYZ")
    q = summary["shared_region_flip_rate"]["QUERY"]
    # SHARED core-linked QUERY events: pos 100, 200, 300, 450 -> 2 flips out of 4
    assert (q["flips"], q["core_linked_events"]) == (2, 4)
    assert q["rate"] == pytest.approx(2 / 4)


def test_truth_rate_and_directions(scenario):
    _, summary, *_ = scenario
    t = summary["shared_region_flip_rate"]["TRUTH"]
    assert (t["flips"], t["core_linked_events"]) == (0, 2)  # pos 100 TP, pos 600 FN
    assert summary["shared_region_flip_directions"] == {"QUERY:FP->TP": 1, "QUERY:TP->FP": 1}


def test_summary_records_inputs_without_local_paths(scenario):
    _, summary, a, b, _ = scenario
    assert summary["inputs"]["A"] == {"label": "v4", "path_name": "a.vcf", "sha256": vf.sha256_file(a)}
    assert str(a.parent) not in json.dumps(summary)


def test_outputs_are_deterministic(scenario):
    rows, summary, _, _, tmp = scenario
    first = vf.write_outputs(rows, summary, tmp / "out1")
    second = vf.write_outputs(rows, summary, tmp / "out2")
    assert first == second


def test_duplicate_allele_in_one_run_is_not_linked(tmp_path):
    a = write(tmp_path / "a.vcf", [rec(100, "A", "G", None, ("0/1", "FP", ".")),
                                   rec(100, "A", "G", None, ("0/1", "TP", "."))])
    b = write(tmp_path / "b.vcf", [rec(100, "A", "G", None, ("0/1", "TP", "."))])
    regions = vf.read_regions(bed(tmp_path / "r.bed", [("chr1", 0, 1000)]))
    rows, summary = vf.compare_runs(vf.read_happy_vcf(a, "A"), vf.read_happy_vcf(b, "B"), regions, regions)
    (r,) = rows
    assert r["link_state"] == "DUPLICATE" and r["status"] == "NOT_COMPARABLE"
    assert summary["shared_region_flip_rate"]["QUERY"]["core_linked_events"] == 0


def test_gzipped_input_matches_plain(tmp_path):
    records = [rec(100, "A", "G", HET_TP, HET_TP)]
    plain = vf.read_happy_vcf(write(tmp_path / "p.vcf", records), "p")
    zipped = vf.read_happy_vcf(write(tmp_path / "z.vcf.gz", records, gz=True), "z")
    assert plain.calls == zipped.calls


@pytest.mark.parametrize("header, message", [
    (HEADER.replace("\tTRUTH\tQUERY", "\tSAMPLE1\tQUERY"), "samples missing"),
    ("##fileformat=VCFv4.2\n", "no #CHROM header"),
])
def test_malformed_headers_fail_closed(tmp_path, header, message):
    path = write(tmp_path / "bad.vcf", [] if "#CHROM" not in header else [], header=header)
    with pytest.raises(vf.VerdictFlipError, match=message):
        vf.read_happy_vcf(path, "bad")


def test_missing_bd_format_fails_closed(tmp_path):
    line = "chr1\t100\t.\tA\tG\t.\tPASS\t.\tGT:BK\t0/1:gm\t0/1:gm\n"
    with pytest.raises(vf.VerdictFlipError, match="FORMAT lacks GT/BD"):
        vf.read_happy_vcf(write(tmp_path / "x.vcf", [line]), "x")


def test_regions_merge_and_half_open_edges(tmp_path):
    regions = vf.read_regions(bed(tmp_path / "r.bed", [("chr1", 0, 10), ("chr1", 10, 20), ("chr1", 30, 40)]))
    assert regions.covers("chr1", 5, 15)          # merged across adjacent intervals
    assert not regions.covers("chr1", 19, 21)     # end is exclusive
    assert regions.overlaps("chr1", 19, 21)
    assert not regions.overlaps("chr1", 20, 30)   # gap
    assert not regions.covers("chr2", 0, 1)


def test_invalid_bed_fails_closed(tmp_path):
    with pytest.raises(vf.VerdictFlipError, match="invalid BED interval"):
        vf.read_regions(bed(tmp_path / "r.bed", [("chr1", 10, 5)]))


def test_cli_end_to_end(scenario):
    _, _, a, b, tmp = scenario
    out = tmp / "cli"
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "s1" / "verdict_flip.py"),
         "--a", str(a), "--a-label", "v4", "--a-regions", str(tmp / "a.bed"),
         "--b", str(b), "--b-label", "v5", "--b-regions", str(tmp / "b.bed"),
         "--out-dir", str(out)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["shared_region_flip_rate"]["QUERY"]["flips"] == 2
    header = (out / "events.tsv").read_text(encoding="utf-8").splitlines()[0].split("\t")
    assert tuple(header) == vf.OUTPUT_COLUMNS


@pytest.mark.parametrize(
    "ref, alts, gt, reason",
    [
        ("A", ["C"], "0/0", vf.GT_NO_ALT),
        ("A", ["C"], "./.", vf.GT_NO_ALT),
        ("A", ["C", "G", "T"], "1/2/3", vf.GT_MULTI_ALT),
        ("A", ["C", "*"], "1/2", vf.SPANNING_ALT),
        ("A", ["C", "<DEL>"], "1/2", vf.SYMBOLIC_ALT),
        ("A", ["C"], "0/2", vf.GT_BAD_INDEX),
        ("A", ["*"], "0/1", vf.SPANNING_ALT),
        ("A", ["<DEL>"], "0/1", vf.SYMBOLIC_ALT),
        ("A", ["C[chr2:5["], "0/1", vf.SYMBOLIC_ALT),
        ("R", ["C"], "0/1", vf.NON_ACGTN),
    ],
)
def test_unkeyed_reason(ref, alts, gt, reason):
    assert vf._side_allele_key("GRCh38", "chr1", 10, ref, alts, gt) is None
    assert vf._unkeyed_reason(ref, alts, gt) == reason


def test_unresolved_rows_carry_reason_and_summary_counts_them(scenario):
    rows, summary, *_ = scenario
    unresolved = [r for r in rows if r["link_state"] == "UNRESOLVED"]
    assert unresolved and all(r["unresolved_reason"] == vf.SPANNING_ALT for r in unresolved)
    assert all(r["unresolved_reason"] == "" for r in rows if r["link_state"] != "UNRESOLVED")
    total = sum(e["n"] for e in summary["unresolved_reasons"])
    assert total == len(unresolved)
    assert {e["run"] for e in summary["unresolved_reasons"]} == {"A", "B"}
    assert summary["tool_version"] == "s1-verdict-flip/0.4.0"
    assert summary["identity_rule"] == "s1-gt-allele-exact/0.2.0"


@pytest.mark.parametrize(
    "alts, gt, expected",
    [
        (["C"], "0/1", "GRCh38|chr1|10|A|C"),
        (["C"], "1/1", "GRCh38|chr1|10|A|C"),
        (["C", "G"], "1/2", "GRCh38|chr1|10|A|C,G"),
        (["G", "C"], "2|1", "GRCh38|chr1|10|A|C,G"),
        (["C", "G"], "0/2", "GRCh38|chr1|10|A|G"),
    ],
)
def test_allele_keys(alts, gt, expected):
    assert vf._side_allele_key("GRCh38", "chr1", 10, "A", alts, gt) == expected


def test_attribution_decomposes_each_runs_verdicts(scenario):
    _rows, summary, *_ = scenario
    att = summary["attribution"]
    assert att["A"] == {
        "QUERY:FP": {"BORDER_OR_OUTSIDE": 1, "FLIP_FROM_TP": 1, "SAME_VERDICT": 1, "UNRESOLVED": 1},
        "QUERY:TP": {"FLIP_FROM_FP": 1, "SAME_VERDICT": 1},
        "TRUTH:FN": {"SAME_VERDICT": 1},
        "TRUTH:TP": {"EVENT_ONLY_IN_RUN": 1, "SAME_VERDICT": 1},
    }
    assert att["B"] == {
        "QUERY:FP": {"BORDER_OR_OUTSIDE": 1, "FLIP_FROM_TP": 1, "REGION_ONLY_IN_RUN": 1,
                     "SAME_VERDICT": 1, "UNRESOLVED": 1},
        "QUERY:TP": {"FLIP_FROM_FP": 1, "SAME_VERDICT": 1},
        "TRUTH:FN": {"SAME_VERDICT": 1},
        "TRUTH:TP": {"EVENT_ONLY_IN_RUN": 1, "SAME_VERDICT": 1},
    }


def test_attribution_totals_equal_per_run_verdict_counts(scenario):
    rows, summary, *_ = scenario
    for run, col in (("A", "verdict_a"), ("B", "verdict_b")):
        for side_verdict, cats in summary["attribution"][run].items():
            side, verdict = side_verdict.split(":")
            assert sum(cats.values()) == sum(1 for r in rows if r["side"] == side and r[col] == verdict)
