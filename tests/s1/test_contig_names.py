from evidence_atlas.s1.contig_names import bare_to_chr_map, declared_contigs

BARE = "##contig=<ID=1,length=248956422>\n##contig=<ID=2,length=242193529>\n##contig=<ID=MT,length=16569>\n#CHROM\n"
CHR = "##contig=<ID=chr1,length=248956422>\n#CHROM\n"


def test_bare_names_are_mapped():
    assert declared_contigs(BARE) == ["1", "2", "MT"]
    assert bare_to_chr_map(BARE, ["chr1", "chr2"]) == {"1": "chr1", "2": "chr2", "MT": "chrM"}


def test_chr_names_and_unrelated_headers_are_left_alone():
    assert bare_to_chr_map(CHR, ["chr1"]) is None
    assert bare_to_chr_map("##contig=<ID=scaffold_9,length=5>\n", ["chr1"]) is None
