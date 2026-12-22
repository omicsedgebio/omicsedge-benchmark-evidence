"""Offline tests for per-context flip rates (synthetic rows)."""

from __future__ import annotations

import pytest

from evidence_atlas.s1 import contexts as cx
from evidence_atlas.s1.verdict_flip import Regions


def row(side, start, end, va, vb, status, region="SHARED", link="LINKED", contig="chr1"):
    return {"side": side, "contig": contig, "start_0based": start, "end_0based": end,
            "verdict_a": va, "verdict_b": vb, "status": status,
            "region_class": region, "link_state": link}


CONTEXTS = {
    "NON_DIFFICULT": Regions({"chr1": [(0, 100)]}),
    "HOMOPOLYMER": Regions({"chr1": [(95, 200)]}),
}

ROWS = [
    row("QUERY", 10, 11, "TP", "TP", "STABLE"),          # easy, stable
    row("QUERY", 20, 21, "FP", "TP", "FLIP"),            # easy, flip
    row("QUERY", 98, 102, "TP", "FP", "FLIP"),           # straddles: overlaps both, not fully easy
    row("QUERY", 150, 151, "TP", "TP", "STABLE"),        # homopolymer only
    row("QUERY", 160, 161, "UNK", "FP", "ASSESSMENT_CHANGE"),  # not core in A: excluded
    row("QUERY", 170, 171, "TP", "FP", "FLIP", region="B_ONLY_REGION"),  # not shared: excluded
    row("TRUTH", 30, 31, "TP", "TP", "STABLE"),
]


def test_context_rates_use_overlap_and_core_shared_denominator():
    rates = cx.context_flip_rates(ROWS, CONTEXTS)["rates"]
    q = lambda g: (rates[g]["QUERY"]["flips"], rates[g]["QUERY"]["core_linked_events"])
    assert q("context:NON_DIFFICULT") == (2, 3)   # 10, 20, 98 overlap [0,100)
    assert q("context:HOMOPOLYMER") == (1, 2)     # 98 and 150 overlap [95,200)
    assert q("h1:NON_DIFFICULT") == (1, 2)        # only fully contained: 10, 20
    assert q("h1:DIFFICULT") == (1, 2)            # straddler 98 + 150
    assert rates["context:NON_DIFFICULT"]["TRUTH"] == {"flips": 0, "core_linked_events": 1, "rate": 0.0}


def test_empty_groups_are_reported_with_null_rate():
    rates = cx.context_flip_rates([], CONTEXTS)["rates"]
    assert rates["context:HOMOPOLYMER"]["QUERY"] == {"flips": 0, "core_linked_events": 0, "rate": None}
    assert set(rates) == {"context:NON_DIFFICULT", "context:HOMOPOLYMER", "h1:DIFFICULT", "h1:NON_DIFFICULT"}


def test_non_difficult_context_is_required():
    with pytest.raises(ValueError, match="NON_DIFFICULT"):
        cx.context_flip_rates(ROWS, {"HOMOPOLYMER": CONTEXTS["HOMOPOLYMER"]})
