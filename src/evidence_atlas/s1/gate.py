"""Reproduction-gate helpers (protocol v1.0 section 8.1).

hap.py's ``summary.csv`` gives counts per (Type, Filter). Counts are summed
over chromosomes, then recall and precision are recomputed from the sums:

- recall = TRUTH.TP / (TRUTH.TP + TRUTH.FN)
- precision = QUERY.TP / (QUERY.TP + QUERY.FP), with
  QUERY.TP = QUERY.TOTAL - QUERY.FP - QUERY.UNK (hap.py's own definition;
  summary.csv has no QUERY.TP column).
"""

from __future__ import annotations

import csv
from pathlib import Path

COUNT_COLUMNS = ("TRUTH.TOTAL", "TRUTH.TP", "TRUTH.FN", "QUERY.TOTAL", "QUERY.FP", "QUERY.UNK",
                 "FP.gt", "FP.al")


def happy_counts(summary_csv: Path) -> dict[str, dict[str, int]]:
    """Integer counts keyed ``"<Type>:<Filter>"`` (e.g. ``"SNP:PASS"``)."""
    out: dict[str, dict[str, int]] = {}
    with Path(summary_csv).open(newline="") as handle:
        for row in csv.DictReader(handle):
            out[f"{row['Type']}:{row['Filter']}"] = {
                c: int(float(row[c])) if row.get(c) not in (None, "") else 0 for c in COUNT_COLUMNS
            }
    return out


def metrics(counts: dict[str, int]) -> dict[str, float | None]:
    tp, fn = counts["TRUTH.TP"], counts["TRUTH.FN"]
    qtp = counts["QUERY.TOTAL"] - counts["QUERY.FP"] - counts["QUERY.UNK"]
    fp = counts["QUERY.FP"]
    return {"recall": tp / (tp + fn) if tp + fn else None,
            "precision": qtp / (qtp + fp) if qtp + fp else None}
