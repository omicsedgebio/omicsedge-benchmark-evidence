"""Reproduction gate (protocol v1.0 section 8.1).

For HG003 and HG004, each callset's S1 hap.py result (v4.2.1 truth, counts
summed over chr1-22 without chr20, recall and precision recomputed from the
sums) is compared with the challenge ``extended.csv`` row
Type in {SNP, INDEL}, Filter PASS, Subtype ``*``, Subset ``*``.

The gate passes if, for each gate sample, the median absolute difference
across callsets is <= 0.5 percentage points for each of SNP recall, SNP
precision, INDEL recall and INDEL precision. Callsets with any absolute
difference > 2 pp are listed. HG002 is computed the same way and reported
descriptively only (it is not part of the gate).
"""

from __future__ import annotations

import csv
from pathlib import Path

from evidence_atlas.s1.gate import metrics
from evidence_atlas.s1_analysis.collect import Collection
from evidence_atlas.s1_analysis.constants import (
    GATE_FILTER, GATE_MEDIAN_ABS_PP, GATE_OUTLIER_PP, GATE_SAMPLES, GATE_TRUTH, GATE_TYPES,
)
from evidence_atlas.s1_analysis.stats import median

METRIC_NAMES = tuple(f"{t}_{m}" for t in GATE_TYPES for m in ("recall", "precision"))


class GateInputError(ValueError):
    pass


def challenge_metrics(extended_csv: Path) -> dict[str, float]:
    """``{"SNP_recall": .., "SNP_precision": .., "INDEL_recall": .., ...}``."""
    found: dict[str, dict[str, str]] = {}
    with Path(extended_csv).open(newline="") as handle:
        for row in csv.DictReader(handle):
            if (row.get("Type") in GATE_TYPES and row.get("Filter") == GATE_FILTER
                    and row.get("Subtype") == "*" and row.get("Subset") == "*"
                    and row.get("Genotype", "*") in ("*", "")):
                if row["Type"] in found:
                    raise GateInputError(f"{extended_csv}: more than one {row['Type']} PASS * * row")
                found[row["Type"]] = row
    missing = [t for t in GATE_TYPES if t not in found]
    if missing:
        raise GateInputError(f"{extended_csv}: no PASS * * row for {missing}")
    return {f"{t}_{m}": float(found[t][f"METRIC.{m.capitalize()}"])
            for t in GATE_TYPES for m in ("recall", "precision")}


def s1_metrics(summary: dict) -> dict[str, float | None]:
    counts = (summary.get("happy_counts") or {}).get(GATE_TRUTH) or {}
    out: dict[str, float | None] = {}
    for t in GATE_TYPES:
        c = counts.get(f"{t}:{GATE_FILTER}")
        m = metrics(c) if c else {"recall": None, "precision": None}
        out[f"{t}_recall"], out[f"{t}_precision"] = m["recall"], m["precision"]
    return out


def compare_sample(coll: Collection, sample: str, challenge: dict[str, Path]) -> dict:
    rows = []
    for job in coll.passed(sample):
        if job.submission_id not in challenge:
            raise GateInputError(f"no challenge extended.csv for {sample} {job.submission_id}")
        ours = s1_metrics(job.summary)
        theirs = challenge_metrics(challenge[job.submission_id])
        diffs = {k: (None if ours[k] is None else 100 * (ours[k] - theirs[k])) for k in METRIC_NAMES}
        rows.append({"submission_id": job.submission_id, "s1": ours, "challenge": theirs,
                     "diff_pp": diffs,
                     "excluded_contigs": sorted((job.summary.get("contigs_excluded") or {}).keys())})
    medians, undefined = {}, {}
    for k in METRIC_NAMES:
        vals = [abs(r["diff_pp"][k]) for r in rows if r["diff_pp"][k] is not None]
        undefined[k] = len(rows) - len(vals)
        medians[k] = median(vals) if vals else None
    outliers = [{"submission_id": r["submission_id"],
                 "metrics_over_2pp": [k for k in METRIC_NAMES
                                      if r["diff_pp"][k] is not None and abs(r["diff_pp"][k]) > GATE_OUTLIER_PP]}
                for r in rows]
    outliers = [o for o in outliers if o["metrics_over_2pp"]]
    passes = bool(rows) and all(m is not None and m <= GATE_MEDIAN_ABS_PP for m in medians.values())
    return {"sample": sample, "callsets": len(rows), "median_abs_diff_pp": medians,
            "undefined_metric_callsets": undefined, "passes": passes,
            "outliers_over_2pp": outliers, "per_callset": rows}


def reproduction_gate(coll: Collection, challenge_by_sample: dict[str, dict[str, Path]]) -> dict:
    gate = {s: compare_sample(coll, s, challenge_by_sample[s]) for s in GATE_SAMPLES}
    descriptive = {}
    if "HG002" in challenge_by_sample:
        descriptive["HG002"] = compare_sample(coll, "HG002", challenge_by_sample["HG002"])
        descriptive["HG002"]["note"] = ("Descriptive only: the challenge scored HG002 against an "
                                        "earlier truth, so HG002 is not part of the gate.")
    status = "GATE_PASS" if all(g["passes"] for g in gate.values()) else "GATE_FAIL"
    return {"section": "8.1", "status": status, "threshold_median_abs_pp": GATE_MEDIAN_ABS_PP,
            "outlier_pp": GATE_OUTLIER_PP, "truth": GATE_TRUTH, "gate": gate,
            "descriptive": descriptive}
