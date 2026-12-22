from evidence_atlas.s1.contig_names import bare_to_chr_map, declared_contigs

BARE = "##contig=<ID=1,length=248956422>\n##contig=<ID=2,length=242193529>\n##contig=<ID=MT,length=16569>\n#CHROM\n"
CHR = "##contig=<ID=chr1,length=248956422>\n#CHROM\n"


def test_bare_names_are_mapped():
    assert declared_contigs(BARE) == ["1", "2", "MT"]
    assert bare_to_chr_map(BARE, ["chr1", "chr2"]) == {"1": "chr1", "2": "chr2", "MT": "chrM"}


def test_chr_names_and_unrelated_headers_are_left_alone():
    assert bare_to_chr_map(CHR, ["chr1"]) is None
    assert bare_to_chr_map("##contig=<ID=scaffold_9,length=5>\n", ["chr1"]) is None


def _survey():
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts" / "s1"))
    spec = importlib.util.spec_from_file_location("hs", root / "scripts" / "s1" / "header_survey.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_survey_renames_bare_names_then_checks_lengths():
    hs = _survey()
    lines = ["##contig=<ID=1,length=248956422>", "##contig=<ID=2,length=999>", "#CHROM\tPOS"]
    r = hs.survey_file(lines, ["chr1", "chr2"], {"chr1": 248956422, "chr2": 242193529})
    assert r["renamed"] and r["eligible"] == 1
    assert r["excluded"] == {"chr2": "EXCLUDED_CONTIG_LENGTH_MISMATCH"}


def test_survey_refuses_off_runner(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert _survey().main(["--out", str(tmp_path / "s.json")]) == 2
