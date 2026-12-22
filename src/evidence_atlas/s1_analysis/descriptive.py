"""Descriptive tables from job summaries (protocol v1.0 sections 8.2 and 8.3).

Nothing here is a hypothesis test. Everything is per callset plus pooled
sums, with medians and 95% bootstrap CIs over callsets (B = 10 000,
seed 20261222). No caller or technology ranking is produced (section 8.2).
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from evidence_atlas.s1_analysis.collect import Collection, JobRecord
from evidence_atlas.s1_analysis.constants import (
    BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL, CONTEXTS, H1_CLASSES, Q1_COMPARISON,
)
from evidence_atlas.s1_analysis.hypotheses import in_context, overall
from evidence_atlas.s1_analysis.stats import bootstrap, median

SIDES = ("QUERY", "TRUTH")

# Which comparisons are reported for which sample (section 8.2).
COMPARISONS = {
    "HG002": ("truth:happy", "truth:happy_allele_level", "truth:aardvark", "engine:v4.2.1",
              "engine:v5.0q"),
    "HG003": ("engine:v4.2.1",),
    "HG004": ("engine:v4.2.1",),
}
ROLE = {
    "truth:happy": "Q1 (headline unit for H2/H1)",
    "truth:happy_allele_level": "Q1 in the allele-level unit (H3 truth side)",
    "truth:aardvark": "Q1 cross-engine check (aardvark's own truth-version comparison)",
    "engine:v4.2.1": "Q2 engine comparison on v4.2.1 (H3 engine side for HG002)",
    "engine:v5.0q": "Q2 engine comparison on v5.0q (sensitivity only: v5.0q regions exclude "
                    "hap.py self-discrepancies)",
}


def _median_stat(rows: Sequence[dict]) -> float | None:
    vals = [r["rate"] for r in rows if r["rate"] is not None]
    return median(vals) if vals else None


def _pooled_stat(rows: Sequence[dict]) -> float | None:
    n = sum(r["core_linked_events"] for r in rows)
    return sum(r["flips"] for r in rows) / n if n else None


def rate_table(jobs: Sequence[JobRecord], comparison: str, side: str, key: str | None = None) -> dict:
    rows = []
    for j in jobs:
        f, n = overall(j, comparison, side) if key is None else in_context(j, comparison, key, side)
        rows.append({"submission_id": j.submission_id, "flips": f, "core_linked_events": n,
                     "rate": f / n if n else None})
    return summarize_rate_rows(rows)


def summarize_rate_rows(rows: list[dict]) -> dict:
    """Median of per-callset rates and pooled rate, each with a bootstrap CI."""
    defined = [r for r in rows if r["rate"] is not None]
    return {
        "callsets": len(rows), "callsets_without_rate": len(rows) - len(defined),
        "median_rate": _median_stat(rows),
        "median_rate_ci": bootstrap(rows, _median_stat, BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL) if defined else None,
        "pooled": {"flips": sum(r["flips"] for r in rows),
                   "core_linked_events": sum(r["core_linked_events"] for r in rows),
                   "rate": _pooled_stat(rows)},
        "pooled_rate_ci": bootstrap(rows, _pooled_stat, BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL) if defined else None,
        "per_callset": rows,
    }


def _sum_dicts(dicts) -> dict[str, int]:
    total: Counter[str] = Counter()
    for d in dicts:
        for k, v in (d or {}).items():
            total[k] += int(v)
    return dict(sorted(total.items()))


def _sum_listed(lists, fields: tuple[str, ...]) -> list[dict]:
    total: Counter[tuple] = Counter()
    for lst in lists:
        for row in lst or []:
            total[tuple(str(row[f]) for f in fields)] += int(row["n"])
    return [dict(zip(fields, k), n=n) for k, n in sorted(total.items())]


def comparison_tables(jobs: Sequence[JobRecord], comparison: str) -> dict:
    cells = [(j, j.summary["merged"][comparison]) for j in jobs]
    out = {"role": ROLE.get(comparison, ""), "sides": {}}
    for side in SIDES:
        side_out = {"overall": rate_table(jobs, comparison, side), "contexts": {}, "h1_classes": {}}
        for ctx in CONTEXTS:
            side_out["contexts"][ctx] = rate_table(jobs, comparison, side, f"context:{ctx}")
        for cls in H1_CLASSES:
            side_out["h1_classes"][cls] = rate_table(jobs, comparison, side, f"h1:{cls}")
        out["sides"][side] = side_out
    out["flip_directions"] = _sum_dicts(c.get("shared_region_flip_directions") for _, c in cells)
    out["link_counts"] = _sum_dicts(c.get("link_counts") for _, c in cells)
    out["counts"] = _sum_listed((c.get("counts") for _, c in cells),
                                ("side", "region_class", "link_state", "status"))
    out["unresolved_reasons"] = _sum_listed((c.get("unresolved_reasons") for _, c in cells),
                                            ("side", "region_class", "run", "reason", "raw_bd"))
    if all("engine_breakdown" in c for _, c in cells):
        out["engine_breakdown"] = _sum_dicts(c["engine_breakdown"] for _, c in cells)
    return out


def q5_attribution(jobs: Sequence[JobRecord]) -> dict:
    """Section 8.3: each run's TP/FP/FN assigned to one attribution class,
    per callset and pooled; the TRUTH.FN and QUERY.FP rows answer Q5."""
    per_callset, pooled = [], {}
    for j in jobs:
        attr = j.summary["merged"][Q1_COMPARISON]["attribution"]
        per_callset.append({"submission_id": j.submission_id, "attribution": attr})
        for run, by_class in attr.items():
            for verdict_class, by_attr in by_class.items():
                bucket = pooled.setdefault(run, {}).setdefault(verdict_class, Counter())
                for k, v in by_attr.items():
                    bucket[k] += int(v)
    pooled = {run: {vc: dict(sorted(c.items())) for vc, c in sorted(v.items())}
              for run, v in sorted(pooled.items())}
    return {"section": "8.3", "comparison": Q1_COMPARISON,
            "runs": {"A": "v4.2.1", "B": "v5.0q"},
            "note": "Descriptive; no hypothesis test. Q5 is read from the TRUTH:FN and QUERY:FP classes.",
            "pooled": pooled, "per_callset": per_callset}


def read_technology_labels(path: Path) -> dict[str, str]:
    with Path(path).open(newline="") as handle:
        return {r["submission_id"]: r["technology"] for r in csv.DictReader(handle, delimiter="\t")}


def technology_breakdown(jobs: Sequence[JobRecord], labels: dict[str, str]) -> dict:
    """Q1 query-side rates grouped by technology label; UNRESOLVED stays its
    own group (section 8.2). Descriptive, no ranking."""
    groups: dict[str, list[JobRecord]] = {}
    for j in jobs:
        groups.setdefault(labels.get(j.submission_id, "UNRESOLVED"), []).append(j)
    return {"comparison": Q1_COMPARISON, "side": "QUERY",
            "note": "Descriptive only; not a technology ranking.",
            "groups": {g: rate_table(js, Q1_COMPARISON, "QUERY") for g, js in sorted(groups.items())}}


def all_descriptive(coll: Collection, labels: dict[str, str]) -> dict:
    out = {"section": "8.2", "samples": {}}
    for sample, comparisons in COMPARISONS.items():
        jobs = coll.passed(sample)
        if not jobs:
            continue
        out["samples"][sample] = {"callsets": len(jobs),
                                  "comparisons": {c: comparison_tables(jobs, c) for c in comparisons}}
    hg002 = coll.passed("HG002")
    out["technology"] = technology_breakdown(hg002, labels)
    out["q5"] = q5_attribution(hg002)
    return out
