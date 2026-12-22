"""Small, dependency-free statistics used by the S1 analysis.

Pure Python on purpose: the analysis has only a few dozen callsets, and
avoiding numpy/scipy means the exact algorithm is visible here and tested,
rather than depending on a library version's defaults.

Choices that the protocol leaves to the implementation are stated in each
docstring and repeated in docs/s1/results/analysis_methods.md.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

Z_95 = 1.959963984540054  # two-sided 95% normal quantile


def median(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("median of no values")
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def quantile(sorted_values: Sequence[float], q: float) -> float:
    """Linear interpolation between order statistics (Hyndman-Fan type 7,
    numpy's default). ``sorted_values`` must already be sorted."""
    n = len(sorted_values)
    if n == 0:
        raise ValueError("quantile of no values")
    h = (n - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, n - 1)
    a, b = sorted_values[lo], sorted_values[hi]
    if a == b:  # also handles inf == inf without producing nan
        return a
    return a + (h - lo) * (b - a)


def bootstrap(items: Sequence[T], statistic: Callable[[Sequence[T]], float | None],
              b: int, seed: int, level: float = 0.95) -> dict[str, object]:
    """Percentile bootstrap, resampling ``items`` (callsets) with replacement.

    One ``random.Random(seed)`` stream; replicate i draws ``len(items)``
    indices with ``randrange``. A replicate whose statistic is undefined
    (None, e.g. a zero denominator) is counted and kept as +inf, so it can
    only widen the upper side; the count is reported.
    """
    if not items:
        raise ValueError("bootstrap of no items")
    rng = random.Random(seed)
    n = len(items)
    reps: list[float] = []
    undefined = 0
    for _ in range(b):
        sample = [items[rng.randrange(n)] for _ in range(n)]
        v = statistic(sample)
        if v is None:
            undefined += 1
            v = math.inf
        reps.append(v)
    reps.sort()
    alpha = (1 - level) / 2
    return {"method": "percentile bootstrap, callsets resampled", "B": b, "seed": seed,
            "level": level, "lower": quantile(reps, alpha), "upper": quantile(reps, 1 - alpha),
            "undefined_replicates": undefined}


def _midranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    return ranks


def wilcoxon_signed_rank(differences: Sequence[float]) -> dict[str, object]:
    """Exact Wilcoxon signed-rank test on paired differences.

    - Zero differences are dropped (Wilcoxon's original handling).
    - Tied |differences| get midranks.
    - The null distribution of W+ (sum of ranks of positive differences) is
      computed exactly by enumerating all 2^n sign assignments with dynamic
      programming over doubled ranks, so it is exact even with ties
      (the conditional permutation distribution).

    Returns W+, n used, and the p-values for alternative "less" (the
    differences tend to be negative), "greater" and two-sided
    (2 x the smaller one-sided p, capped at 1).
    """
    nonzero = [d for d in differences if d != 0]
    n = len(nonzero)
    zeros = len(differences) - n
    if n == 0:
        return {"n_used": 0, "n_zero_dropped": zeros, "w_plus": 0.0,
                "p_less": 1.0, "p_greater": 1.0, "p_two_sided": 1.0}
    ranks = _midranks([abs(d) for d in nonzero])
    doubled = [round(2 * r) for r in ranks]  # midranks are multiples of 0.5
    w_plus2 = sum(r2 for r2, d in zip(doubled, nonzero) if d > 0)
    total = sum(doubled)
    counts = [0] * (total + 1)
    counts[0] = 1
    for r2 in doubled:
        for s in range(total, r2 - 1, -1):
            counts[s] += counts[s - r2]
    denom = 2 ** n
    p_less = sum(counts[: w_plus2 + 1]) / denom
    p_greater = sum(counts[w_plus2:]) / denom
    return {"n_used": n, "n_zero_dropped": zeros, "w_plus": w_plus2 / 2,
            "p_less": p_less, "p_greater": p_greater,
            "p_two_sided": min(1.0, 2 * min(p_less, p_greater)),
            "method": "exact (all sign assignments), zeros dropped, midranks for ties"}


def wilson_interval(k: int, n: int, z: float = Z_95) -> dict[str, float | int | None]:
    """Wilson score interval for k successes out of n."""
    if n == 0:
        return {"k": k, "n": n, "proportion": None, "lower": None, "upper": None}
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"k": k, "n": n, "proportion": p, "lower": centre - half, "upper": centre + half}


def cohen_kappa(first: Sequence[str], second: Sequence[str]) -> dict[str, float | int | None]:
    """Unweighted Cohen's kappa for two passes over the same cases."""
    if len(first) != len(second):
        raise ValueError("kappa needs paired labels")
    n = len(first)
    if n == 0:
        return {"n": 0, "observed_agreement": None, "kappa": None}
    cats = sorted(set(first) | set(second))
    po = sum(a == b for a, b in zip(first, second)) / n
    pe = sum((first.count(c) / n) * (second.count(c) / n) for c in cats)
    kappa = None if pe == 1 else (po - pe) / (1 - pe)
    return {"n": n, "observed_agreement": po, "expected_agreement": pe, "kappa": kappa}
