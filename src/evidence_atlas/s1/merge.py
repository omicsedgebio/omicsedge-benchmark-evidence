"""Merge per-chromosome S1 summaries into one, without keeping event rows.

A genome-wide job compares one chromosome at a time, so memory stays bounded.
Every quantity in an S1 summary is a count, so summaries add:

- integers are summed;
- a dict holding ``flips`` and ``core_linked_events`` gets its ``rate``
  recomputed from the summed counts (rates are never averaged);
- a list of dicts with an ``n`` field is merged by its other fields;
- any other value (tool version, identity rule, notes) must be identical in
  every part, or the merge fails: parts from different code must not mix.

``tests/s1/test_merge.py`` checks that merging per-chromosome summaries gives
exactly the summary of all rows compared together.
"""

from __future__ import annotations

from typing import Any, Iterable


class MergeError(ValueError):
    """Parts that cannot be merged (different structure or code versions)."""


def _merge_counted_list(items: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    # Keyed and sorted by the non-``n`` values in field order, as summarize() sorts.
    acc: dict[tuple, dict[str, Any]] = {}
    for part in items:
        for entry in part:
            key = tuple(str(v) for k, v in entry.items() if k != "n")
            if key in acc:
                acc[key]["n"] += entry["n"]
            else:
                acc[key] = dict(entry)
    return [acc[k] for k in sorted(acc)]


def _merge(values: list[Any], path: str) -> Any:
    first = values[0]
    if isinstance(first, bool) or first is None or isinstance(first, (str, float)):
        if any(v != first for v in values):
            if first is None or isinstance(first, float) or any(v is None for v in values):
                # rates are recomputed by the parent; anything else must agree
                return None
            raise MergeError(f"{path}: parts disagree ({values[0]!r} vs others)")
        return first
    if isinstance(first, int):
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in values):
            raise MergeError(f"{path}: mixed types")
        return sum(values)
    if isinstance(first, list):
        if all(isinstance(e, dict) and "n" in e for part in values for e in part):
            return _merge_counted_list(values)
        if any(v != first for v in values):
            raise MergeError(f"{path}: lists differ between parts")
        return first
    if isinstance(first, dict):
        keys = sorted({k for v in values for k in v})
        out = {}
        for k in keys:
            present = [v[k] for v in values if k in v]
            out[k] = _merge(present, f"{path}.{k}")
        if "flips" in out and "core_linked_events" in out:
            d = out["core_linked_events"]
            out["rate"] = (out["flips"] / d) if d else None
        return out
    raise MergeError(f"{path}: unsupported type {type(first).__name__}")


def merge_summaries(parts: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Add up S1 summaries (per chromosome) into one; rates recomputed."""
    parts = list(parts)
    if not parts:
        raise MergeError("nothing to merge")
    return _merge(parts, "$")
