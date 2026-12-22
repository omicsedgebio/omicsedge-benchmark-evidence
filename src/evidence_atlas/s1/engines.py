"""Engine comparison for S1 Q2/H3: hap.py (+vcfeval) versus aardvark.

aardvark writes two labelled VCFs (``truth.vcf.gz``: TP/FN, ``query.vcf.gz``:
TP/FP) and splits multi-allelic sites into one entry per ALT allele, scoring
each separately. hap.py gives one verdict per record-side. To compare like
with like, both runs are put on an **allele-level** unit:

- identity key ``ASM|contig|POS|REF|ALT`` built from the ALT sequence;
- a hap.py het-alt record-side (key ``...|ALT1,ALT2``) becomes two allele
  calls that inherit its verdict, and those keys are recorded as
  ``expanded``. Flips on expanded keys are reported separately, because they
  can reflect the different scoring unit rather than an engine disagreement.

The truth-version comparison (Q1) keeps the record-side identity rule
``s1-gt-allele-exact/0.2.0``; this allele-level unit is used only for Q2.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Iterable

from .verdict_flip import (
    FLIP,
    VerdictFlipError,
    RunCalls,
    SideCall,
    _carried_alleles,
    _open_text,
    sha256_file,
)

ENGINE_IDENTITY_RULE = "s1-allele-level/0.1.0"


def _read_labelled_vcf(path: Path, side: str, assembly: str, run: RunCalls) -> None:
    sample_col: int | None = None
    for line_no, line in enumerate(_open_text(path), 1):
        if line.startswith("##"):
            continue
        fields = line.rstrip("\n").split("\t")
        if line.startswith("#CHROM"):
            if len(fields) < 10:
                raise VerdictFlipError(f"{path}: labelled VCF has no sample column")
            sample_col = 9  # aardvark writes one sample per labelled VCF
            continue
        if sample_col is None:
            raise VerdictFlipError(f"{path}:{line_no}: data before #CHROM header")
        contig, pos_text, ref, alt_text, fmt = fields[0], fields[1], fields[3], fields[4], fields[8]
        keys = fmt.split(":")
        if "BD" not in keys or "GT" not in keys:
            raise VerdictFlipError(f"{path}:{line_no}: FORMAT lacks GT/BD")
        values = dict(zip(keys, fields[sample_col].split(":")))
        raw_bd = values.get("BD", ".")
        if raw_bd in (".", ""):
            continue
        pos = int(pos_text)
        alts = [] if alt_text == "." else alt_text.split(",")
        gt = values.get("GT", ".")
        carried, reason = _carried_alleles(ref, alts, gt)
        start0 = pos - 1
        base = SideCall(side=side, contig=contig, start0=start0, end0=start0 + len(ref),
                        allele_key=None, raw_bd=raw_bd, raw_bk=values.get("RI", "."),
                        unresolved_reason=reason)
        if carried is None:
            run.calls.append(base)
            continue
        for alt in carried:
            run.calls.append(replace(base, allele_key=f"{assembly}|{contig}|{pos}|{ref.upper()}|{alt}",
                                     unresolved_reason=""))
    if sample_col is None:
        raise VerdictFlipError(f"{path}: no #CHROM header found")


def read_aardvark(truth_vcf: Path, query_vcf: Path, label: str, assembly: str = "GRCh38") -> RunCalls:
    """Read aardvark's labelled truth and query VCFs into allele-level calls."""
    truth_vcf, query_vcf = Path(truth_vcf), Path(query_vcf)
    run = RunCalls(label=label, path=query_vcf,
                   sha256=f"{sha256_file(truth_vcf)}+{sha256_file(query_vcf)}")
    _read_labelled_vcf(truth_vcf, "TRUTH", assembly, run)
    _read_labelled_vcf(query_vcf, "QUERY", assembly, run)
    return run


def to_allele_level(run: RunCalls) -> tuple[RunCalls, set[tuple[str, str]]]:
    """Split het-alt keys (``...|A1,A2``) into per-allele calls; return expanded keys."""
    out = RunCalls(label=run.label, path=run.path, sha256=run.sha256)
    expanded: set[tuple[str, str]] = set()
    for call in run.calls:
        key = call.allele_key
        if key is None or "," not in key.rsplit("|", 1)[1]:
            out.calls.append(call)
            continue
        prefix, alts = key.rsplit("|", 1)
        for alt in alts.split(","):
            k = f"{prefix}|{alt}"
            expanded.add((call.side, k))
            out.calls.append(replace(call, allele_key=k))
    return out, expanded


def engine_flip_breakdown(rows: Iterable[dict[str, object]], expanded: set[tuple[str, str]]) -> dict[str, int]:
    """Count engine flips on ordinary allele keys and on keys expanded from hap.py het-alts."""
    out = {"flips_total": 0, "flips_on_expanded_het_alt": 0}
    for r in rows:
        if r["status"] == FLIP and r["region_class"] == "SHARED":
            out["flips_total"] += 1
            if (str(r["side"]), str(r["allele_key"])) in expanded:
                out["flips_on_expanded_het_alt"] += 1
    out["flips_excluding_expanded"] = out["flips_total"] - out["flips_on_expanded_het_alt"]
    return out
