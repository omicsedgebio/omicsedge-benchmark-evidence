"""H2 (primary), H1 and H3 (protocol v1.0 section 3), from job summaries only.

Unit (section 3): per callset, query side, SHARED region, LINKED events with
a core verdict in both runs. Each job's ``merged`` block already holds the
per-comparison flips and denominators summed over its compared chromosomes;
rates are recomputed here from those sums.

Pool: the HG002 jobs that passed (62 planned). A callset whose denominator
is zero has no rate; it is listed, not imputed.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from evidence_atlas.s1_analysis.collect import Collection, JobRecord
from evidence_atlas.s1_analysis.constants import (
    BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL, CONFIRMATORY_SAMPLE, CONTEXTS, H1_CI_LOWER_THRESHOLD,
    H1_RATIO_THRESHOLD, H2_CONTEXT_THRESHOLD, H2_MEDIAN_THRESHOLD, H3_ALPHA, H3_ENGINE_COMPARISON,
    H3_TRUTH_COMPARISON, HEADLINE_SIDE, Q1_COMPARISON,
)
from evidence_atlas.s1_analysis.stats import bootstrap, median, wilcoxon_signed_rank


class AnalysisInputError(ValueError):
    pass


def _cell(job: JobRecord, comparison: str) -> dict:
    merged = job.summary.get("merged") or {}
    if comparison not in merged:
        raise AnalysisInputError(f"{job.sample} {job.submission_id}: no {comparison!r} block")
    return merged[comparison]


def overall(job: JobRecord, comparison: str, side: str = HEADLINE_SIDE) -> tuple[int, int]:
    c = _cell(job, comparison)["shared_region_flip_rate"][side]
    return int(c["flips"]), int(c["core_linked_events"])


def in_context(job: JobRecord, comparison: str, key: str, side: str = HEADLINE_SIDE) -> tuple[int, int]:
    rates = _cell(job, comparison)["contexts"]["rates"]
    c = rates.get(key, {}).get(side) or {"flips": 0, "core_linked_events": 0}
    return int(c["flips"]), int(c["core_linked_events"])


def _rate(f: int, n: int) -> float | None:
    return f / n if n else None


def per_callset_rates(jobs: Sequence[JobRecord], comparison: str, side: str = HEADLINE_SIDE) -> list[dict]:
    out = []
    for j in jobs:
        f, n = overall(j, comparison, side)
        out.append({"submission_id": j.submission_id, "flips": f, "core_linked_events": n,
                    "rate": _rate(f, n)})
    return out


def _median_of_defined(rows: list[dict]) -> tuple[float | None, int]:
    vals = [r["rate"] for r in rows if r["rate"] is not None]
    return (median(vals) if vals else None), len(rows) - len(vals)


def h2(jobs: Sequence[JobRecord]) -> dict:
    """Median across callsets of the per-callset Q1 rate >= 0.1%, or, for at
    least one of the five contexts, median per-context rate >= 1%."""
    overall_rows = per_callset_rates(jobs, Q1_COMPARISON)
    med, undefined = _median_of_defined(overall_rows)
    contexts = {}
    for ctx in CONTEXTS:
        rows = []
        for j in jobs:
            f, n = in_context(j, Q1_COMPARISON, f"context:{ctx}")
            rows.append({"submission_id": j.submission_id, "flips": f, "core_linked_events": n,
                         "rate": _rate(f, n)})
        cmed, cund = _median_of_defined(rows)
        contexts[ctx] = {"median_rate": cmed, "callsets_without_rate": cund,
                         "meets_threshold": cmed is not None and cmed >= H2_CONTEXT_THRESHOLD,
                         "per_callset": rows}
    overall_ok = med is not None and med >= H2_MEDIAN_THRESHOLD
    any_ctx = any(c["meets_threshold"] for c in contexts.values())
    return {
        "id": "H2", "role": "primary", "comparison": Q1_COMPARISON, "side": HEADLINE_SIDE,
        "identity_rule": "s1-gt-allele-exact/0.2.0",
        "callsets": len(jobs), "callsets_without_rate": undefined,
        "median_rate": med, "threshold_median": H2_MEDIAN_THRESHOLD,
        "threshold_context_median": H2_CONTEXT_THRESHOLD,
        "overall_meets_threshold": overall_ok, "contexts": contexts,
        "supported": overall_ok or any_ctx,
        "verdict": "SUPPORTED" if (overall_ok or any_ctx) else "NOT_SUPPORTED (reported as a negative result)",
        "per_callset": overall_rows,
        "median_rate_ci": bootstrap(overall_rows, _median_rate_stat, BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL)
        if any(r["rate"] is not None for r in overall_rows) else None,
    }


def _median_rate_stat(rows: Sequence[dict]) -> float | None:
    vals = [r["rate"] for r in rows if r["rate"] is not None]
    return median(vals) if vals else None


def _pooled_ratio(cells: Sequence[dict]) -> float | None:
    fd = sum(c["DIFFICULT"][0] for c in cells)
    nd = sum(c["DIFFICULT"][1] for c in cells)
    fn = sum(c["NON_DIFFICULT"][0] for c in cells)
    nn = sum(c["NON_DIFFICULT"][1] for c in cells)
    if nd == 0 or nn == 0 or (fd == 0 and fn == 0):
        return None
    if fn == 0:  # flips only in DIFFICULT: the ratio is unbounded
        return math.inf
    return (fd / nd) / (fn / nn)


def h1(jobs: Sequence[JobRecord]) -> dict:
    """Pooled (sum flips / sum events, DIFFICULT) / (same, NON_DIFFICULT);
    95% percentile bootstrap over callsets, B = 10 000, seed 20261222."""
    cells = [{"submission_id": j.submission_id,
              "DIFFICULT": in_context(j, Q1_COMPARISON, "h1:DIFFICULT"),
              "NON_DIFFICULT": in_context(j, Q1_COMPARISON, "h1:NON_DIFFICULT")} for j in jobs]
    ratio = _pooled_ratio(cells)
    ci = bootstrap(cells, _pooled_ratio, BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL)
    supported = ratio is not None and ratio >= H1_RATIO_THRESHOLD and ci["lower"] > H1_CI_LOWER_THRESHOLD
    totals = {k: [sum(c[k][0] for c in cells), sum(c[k][1] for c in cells)] for k in ("DIFFICULT", "NON_DIFFICULT")}
    return {"id": "H1", "role": "secondary", "comparison": Q1_COMPARISON, "side": HEADLINE_SIDE,
            "pooled_ratio": ratio, "ci": ci,
            "pooled_counts": {k: {"flips": v[0], "core_linked_events": v[1]} for k, v in totals.items()},
            "threshold_ratio": H1_RATIO_THRESHOLD, "threshold_ci_lower": H1_CI_LOWER_THRESHOLD,
            "supported": supported, "verdict": "SUPPORTED" if supported else "NOT_SUPPORTED",
            "per_callset": [{"submission_id": c["submission_id"],
                             "DIFFICULT": {"flips": c["DIFFICULT"][0], "core_linked_events": c["DIFFICULT"][1]},
                             "NON_DIFFICULT": {"flips": c["NON_DIFFICULT"][0],
                                               "core_linked_events": c["NON_DIFFICULT"][1]}}
                            for c in cells]}


def _paired(jobs: Sequence[JobRecord], use_breakdown_excluding_expanded: bool = False) -> list[dict]:
    pairs = []
    for j in jobs:
        tf, tn = overall(j, H3_TRUTH_COMPARISON)
        ef, en = overall(j, H3_ENGINE_COMPARISON)
        if use_breakdown_excluding_expanded:
            tf = int(_cell(j, H3_TRUTH_COMPARISON)["engine_breakdown"]["flips_excluding_expanded"])
            ef = int(_cell(j, H3_ENGINE_COMPARISON)["engine_breakdown"]["flips_excluding_expanded"])
        pairs.append({"submission_id": j.submission_id,
                      "truth": {"flips": tf, "core_linked_events": tn, "rate": _rate(tf, tn)},
                      "engine": {"flips": ef, "core_linked_events": en, "rate": _rate(ef, en)}})
    return pairs


def _median_ratio(pairs: Sequence[dict]) -> float | None:
    vals = [p["engine"]["rate"] / p["truth"]["rate"] for p in pairs
            if p["engine"]["rate"] is not None and p["truth"]["rate"]]
    return median(vals) if vals else None


def _h3_from_pairs(pairs: list[dict]) -> dict:
    usable = [p for p in pairs if p["engine"]["rate"] is not None and p["truth"]["rate"] is not None]
    test = wilcoxon_signed_rank([p["engine"]["rate"] - p["truth"]["rate"] for p in usable])
    ratio = _median_ratio(usable)
    ratio_ci = bootstrap(usable, _median_ratio, BOOTSTRAP_B, BOOTSTRAP_SEED, CI_LEVEL) if usable else None
    return {"callsets_paired": len(usable), "callsets_without_pair": len(pairs) - len(usable),
            "wilcoxon": test, "p_one_sided_engine_less": test["p_less"],
            "p_two_sided": test["p_two_sided"],
            "median_paired_ratio_engine_over_truth": ratio,
            "median_paired_ratio_ci": ratio_ci,
            "callsets_with_zero_truth_rate": sum(1 for p in usable if p["truth"]["rate"] == 0),
            "per_callset": pairs}


def h3(jobs: Sequence[JobRecord]) -> dict:
    """Paired per callset, allele-level unit: one-sided Wilcoxon, engine < truth."""
    main = _h3_from_pairs(_paired(jobs))
    supported = main["callsets_paired"] > 0 and main["p_one_sided_engine_less"] < H3_ALPHA
    main.update({"id": "H3", "role": "secondary", "side": HEADLINE_SIDE,
                 "identity_rule": "s1-allele-level/0.1.0",
                 "truth_comparison": H3_TRUTH_COMPARISON, "engine_comparison": H3_ENGINE_COMPARISON,
                 "alpha": H3_ALPHA, "supported": supported,
                 "verdict": "SUPPORTED" if supported else "NOT_SUPPORTED"})
    return main


def h3_sensitivity_excluding_split_het_alt(jobs: Sequence[JobRecord]) -> dict:
    """Section 8.2 sensitivity: flips on split het-alt keys removed from both
    numerators. Denominators are unchanged (the job records do not split
    them), which is stated with the result. Not confirmatory."""
    out = _h3_from_pairs(_paired(jobs, use_breakdown_excluding_expanded=True))
    out.update({"role": "sensitivity (not confirmatory)",
                "note": "Numerators exclude flips on split het-alt keys; denominators unchanged."})
    return out


def confirmatory_pool(coll: Collection) -> list[JobRecord]:
    return coll.passed(CONFIRMATORY_SAMPLE)
