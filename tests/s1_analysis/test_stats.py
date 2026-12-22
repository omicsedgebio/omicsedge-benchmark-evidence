"""Statistics checked against hand-computed or brute-force values."""

from __future__ import annotations

import itertools
import math

import pytest

from evidence_atlas.s1_analysis import stats


def test_median_and_quantile():
    assert stats.median([3, 1, 2]) == 2
    assert stats.median([4, 1, 2, 3]) == 2.5
    s = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert stats.quantile(s, 0.0) == 1.0 and stats.quantile(s, 1.0) == 5.0
    assert stats.quantile(s, 0.25) == 2.0  # numpy.percentile(s, 25) == 2.0
    assert stats.quantile([1.0, 2.0], 0.975) == pytest.approx(1.975)
    assert stats.quantile([1.0, math.inf, math.inf], 0.9) == math.inf


def _brute_force_p_less(d):
    nz = [x for x in d if x != 0]
    ranks = stats._midranks([abs(x) for x in nz])
    w_obs = sum(r for r, x in zip(ranks, nz) if x > 0)
    hits = total = 0
    for signs in itertools.product((0, 1), repeat=len(nz)):
        w = sum(r for r, s in zip(ranks, signs) if s)
        hits += w <= w_obs + 1e-12
        total += 1
    return hits / total


@pytest.mark.parametrize("d", [
    [-0.3, -0.1, 0.2, -0.5, -0.4, -0.6, 0.05],
    [1, 2, 3, 4, 5],
    [-1, -2, -2, 3, -4, 0, -4, 5],  # ties and a zero
])
def test_wilcoxon_exact_matches_brute_force(d):
    r = stats.wilcoxon_signed_rank(d)
    assert r["p_less"] == pytest.approx(_brute_force_p_less(d))


def test_wilcoxon_known_extremes():
    r = stats.wilcoxon_signed_rank([-1, -2, -3, -4, -5])
    assert r["w_plus"] == 0 and r["p_less"] == pytest.approx(1 / 32)
    assert r["p_two_sided"] == pytest.approx(2 / 32)
    r = stats.wilcoxon_signed_rank([1, 2, 3, 4, 5])
    assert r["p_less"] == 1.0 and r["p_greater"] == pytest.approx(1 / 32)


def test_wilcoxon_hand_computed_value():
    # Only the smallest |d| is positive, so W+ = 1. Under the null, the sign
    # subsets with rank sum <= 1 are {} and {1}: p = 2 / 2**9.
    d =[-0.9, -0.8, -0.7, -0.6, 0.1, -0.5, -0.4, -0.3, -0.2]
    r = stats.wilcoxon_signed_rank(d)
    assert r["w_plus"] == 1.0
    assert r["p_less"] == pytest.approx(2 / 512)


def test_wilson_interval():
    w = stats.wilson_interval(10, 20)
    assert w["lower"] == pytest.approx(0.2993, abs=1e-4) and w["upper"] == pytest.approx(0.7007, abs=1e-4)
    w = stats.wilson_interval(0, 10)
    assert w["lower"] == pytest.approx(0.0, abs=1e-12) and w["upper"] == pytest.approx(0.2775, abs=1e-4)
    assert stats.wilson_interval(0, 0)["lower"] is None


def test_cohen_kappa():
    a = ["v5", "v5", "v4", "v4", "u"] * 4
    assert stats.cohen_kappa(a, a)["kappa"] == pytest.approx(1.0)
    b = ["v5", "v4", "v4", "v4", "u"] * 4
    k = stats.cohen_kappa(a, b)
    po = 16 / 20
    pe = (8 / 20) * (4 / 20) + (8 / 20) * (12 / 20) + (4 / 20) * (4 / 20)
    assert k["kappa"] == pytest.approx((po - pe) / (1 - pe))


def test_bootstrap_is_deterministic_and_counts_undefined():
    items = list(range(10))
    f = lambda xs: sum(xs) / len(xs)  # noqa: E731
    a = stats.bootstrap(items, f, 500, 20261222)
    b = stats.bootstrap(items, f, 500, 20261222)
    assert a == b and a["lower"] < 4.5 < a["upper"]
    c = stats.bootstrap(items, lambda xs: None if 0 in xs else 1.0, 200, 1)
    assert c["undefined_replicates"] > 0 and c["upper"] == math.inf
