"""Row-level aggregation: variant type / indel length, and the curation pool.

Reads the per-job ``q1_events.tsv.gz``, ``engine_events.tsv.gz`` and
``flips.tsv.gz`` streams. Only aggregate counts leave this module, with one
exception: the Q4 curation pool, which by protocol section 8.4 comes only
from HG002, chromosomes 1-10 (the follow-up ML training split) and
non-held-out callsets. Rows of validation/test chromosomes and held-out
callsets are counted but never written out (section 7.3).

This runs in GitHub Actions only (project rule: no event-row analysis on a
workstation).
"""

from __future__ import annotations

import gzip
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from evidence_atlas.s1_analysis.constants import INDEL_BINS, Q1_COMPARISON

CORE = {"TP", "FP", "FN"}


def classify_key(allele_key: str) -> tuple[str, str]:
    """(variant type, length bin) from an identity key (section 6.7).

    Key: ``ASM|contig|POS|REF|ALT`` or, for a het-alt pair, ``...|ALT1,ALT2``.
    - SNV: REF and ALT both 1 bp.
    - insertion: REF 1 bp, ALT longer, sharing the first base.
    - deletion: ALT 1 bp, REF longer, sharing the first base.
    - complex: everything else. A het-alt pair key has two ALTs, so under
      this rule it is complex; it is also counted on its own (``het_alt_pair``)
      so the reader can see how much of "complex" it is.
    Indel length bins 1-5, 6-15, 16-49 bp; longer indels go to ``50+``,
    SNV and complex to ``NA``.
    """
    parts = allele_key.split("|")
    if len(parts) != 5:
        raise ValueError(f"not an identity key: {allele_key!r}")
    ref, alt = parts[3], parts[4]
    if "," in alt:
        return "complex", "NA"
    if len(ref) == 1 and len(alt) == 1:
        return "SNV", "NA"
    if len(ref) == 1 and len(alt) > 1 and alt[0] == ref[0]:
        return "insertion", length_bin(len(alt) - 1)
    if len(alt) == 1 and len(ref) > 1 and ref[0] == alt[0]:
        return "deletion", length_bin(len(ref) - 1)
    return "complex", "NA"


def length_bin(length: int) -> str:
    for lo, hi in INDEL_BINS:
        if lo <= length <= hi:
            return f"{lo}-{hi}"
    return "50+"


def read_rows(path: Path) -> Iterator[dict[str, str]]:
    with gzip.open(path, "rt", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        for line in handle:
            values = line.rstrip("\n").split("\t")
            yield dict(zip(header, values))


def _denominator_row(r: dict[str, str]) -> bool:
    return (r["region_class"] == "SHARED" and r["link_state"] == "LINKED"
            and r["verdict_a"] in CORE and r["verdict_b"] in CORE)


def type_counts(rows: Iterable[dict[str, str]], default_comparison: str | None = None) -> dict:
    """``{comparison: {side: {"SNV|NA": [flips, events], ...}}}`` plus het-alt counts."""
    counts: dict[str, dict[str, Counter]] = {}
    het_alt: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if not _denominator_row(r):
            continue
        comp = r.get("comparison") or default_comparison
        vtype, lbin = classify_key(r["allele_key"])
        cell = counts.setdefault(comp, {}).setdefault(r["side"], Counter())
        k = f"{vtype}|{lbin}"
        cell[k + "|events"] += 1
        if r["status"] == "FLIP":
            cell[k + "|flips"] += 1
        if "," in r["allele_key"].split("|")[4]:
            het_alt[(comp, r["side"])] += 1
    out: dict[str, dict] = {}
    for comp, sides in counts.items():
        out[comp] = {}
        for side, c in sides.items():
            cells: dict[str, dict[str, int]] = {}
            for k, n in c.items():
                cls, _, what = k.rpartition("|")
                cells.setdefault(cls, {"flips": 0, "core_linked_events": 0})
                cells[cls]["flips" if what == "flips" else "core_linked_events"] += n
            out[comp][side] = {"classes": dict(sorted(cells.items())),
                               "het_alt_pair_events": het_alt[(comp, side)]}
    return out


def job_type_counts(job_dir: Path) -> dict:
    """Variant-type counts for one job's row files (Q1 and engine comparisons)."""
    out: dict = {}
    q1 = job_dir / "q1_events.tsv.gz"
    if q1.exists():
        out.update(type_counts(read_rows(q1), default_comparison=Q1_COMPARISON))
    eng = job_dir / "engine_events.tsv.gz"
    if eng.exists():
        out.update(type_counts(read_rows(eng)))
    return out


def aggregate_type_counts(per_job: dict[str, dict]) -> dict:
    """Combine ``job_type_counts`` of one sample's callsets into rate tables
    (median and pooled, with bootstrap CIs) per comparison, side and class.
    A callset with no events in a class has no rate there (not zero)."""
    from evidence_atlas.s1_analysis.descriptive import summarize_rate_rows

    keys: set[tuple[str, str, str]] = set()
    for counts in per_job.values():
        for comp, sides in counts.items():
            for side, v in sides.items():
                keys.update((comp, side, cls) for cls in v["classes"])
    out: dict = {}
    for comp, side, cls in sorted(keys):
        rows = []
        for sid in sorted(per_job):
            c = per_job[sid].get(comp, {}).get(side, {}).get("classes", {}).get(cls)
            f, n = (c["flips"], c["core_linked_events"]) if c else (0, 0)
            rows.append({"submission_id": sid, "flips": f, "core_linked_events": n,
                         "rate": f / n if n else None})
        out.setdefault(comp, {}).setdefault(side, {})[cls] = summarize_rate_rows(rows)
    het = {}
    for counts in per_job.values():
        for comp, sides in counts.items():
            for side, v in sides.items():
                het[f"{comp}:{side}"] = het.get(f"{comp}:{side}", 0) + v["het_alt_pair_events"]
    return {"section": "6.7 / 8.2", "tables": out, "het_alt_pair_events_in_complex": dict(sorted(het.items()))}


def curation_pool_rows(flips_tsv: Path, submission_id: str, train_contigs: set[str],
                       held_out: set[str]) -> list[dict[str, str]]:
    """Q4 pool rows from one HG002 job: query-side Q1 flips, SHARED, LINKED,
    chromosomes 1-10, and only if the callset is not held out."""
    if submission_id in held_out:
        return []
    keep = []
    for r in read_rows(flips_tsv):
        if (r["comparison"] == Q1_COMPARISON and r["side"] == "QUERY" and r["status"] == "FLIP"
                and r["region_class"] == "SHARED" and r["link_state"] == "LINKED"
                and r["contig"] in train_contigs):
            keep.append({"submission_id": submission_id, **{k: r[k] for k in (
                "allele_key", "contig", "start_0based", "end_0based", "verdict_a", "verdict_b",
                "raw_bd_a", "raw_bd_b", "direction")}})
    return keep
