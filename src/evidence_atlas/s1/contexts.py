"""Per-context shared-region flip rates for S1 (H1 and the context arm of H2).

Contexts are the five Atlas v1 GIAB v3.6 stratifications
(``data/phase2/context_beds.tsv``). Membership rule (S1 protocol):

- an event is *in* a context if its reference span [start, end) overlaps
  the context BED (the usual stratification convention; contexts overlap
  each other, so one event can be in several);
- for H1, an event is ``NON_DIFFICULT`` only if its span is *fully inside*
  ``notinalldifficultregions``; every other event is ``DIFFICULT``. A
  boundary-straddling event is therefore never counted as easy.

Rates use the same denominator as the headline rate: SHARED-region,
LINKED events with core verdicts (TP/FP/FN) in both runs, per side.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping

from .verdict_flip import CORE_VERDICTS, FLIP, LINKED, SHARED, SIDES, Regions

NON_DIFFICULT_CONTEXT = "NON_DIFFICULT"
H1_NON_DIFFICULT = "NON_DIFFICULT"
H1_DIFFICULT = "DIFFICULT"


def _rate(flips: int, denominator: int) -> dict[str, object]:
    return {"flips": flips, "core_linked_events": denominator,
            "rate": (flips / denominator) if denominator else None}


def context_flip_rates(
    rows: Iterable[Mapping[str, object]], contexts: Mapping[str, Regions]
) -> dict[str, object]:
    """Flip rates per context and for the H1 DIFFICULT / NON_DIFFICULT split."""
    if NON_DIFFICULT_CONTEXT not in contexts:
        raise ValueError(f"contexts must include {NON_DIFFICULT_CONTEXT}")
    denom: Counter[tuple[str, str]] = Counter()
    flips: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if r["region_class"] != SHARED or r["link_state"] != LINKED:
            continue
        if r["verdict_a"] not in CORE_VERDICTS or r["verdict_b"] not in CORE_VERDICTS:
            continue
        side, contig = str(r["side"]), str(r["contig"])
        start, end = int(r["start_0based"]), int(r["end_0based"])
        is_flip = r["status"] == FLIP
        groups = [name for name, regions in contexts.items() if regions.overlaps(contig, start, end)]
        h1 = (H1_NON_DIFFICULT if contexts[NON_DIFFICULT_CONTEXT].covers(contig, start, end)
              else H1_DIFFICULT)
        for g in [f"context:{name}" for name in groups] + [f"h1:{h1}"]:
            denom[(g, side)] += 1
            flips[(g, side)] += is_flip

    groups = sorted({g for g, _side in denom} | {f"context:{n}" for n in contexts}
                    | {f"h1:{H1_DIFFICULT}", f"h1:{H1_NON_DIFFICULT}"})
    out: dict[str, object] = {}
    for g in groups:
        out[g] = {side: _rate(flips[(g, side)], denom[(g, side)]) for side in SIDES}
    return {
        "membership_rule": "overlap for contexts; full containment in notinalldifficultregions for H1 NON_DIFFICULT",
        "rates": out,
    }
