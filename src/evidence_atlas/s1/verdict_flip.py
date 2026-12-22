"""Event-level verdict comparison between two hap.py benchmark runs.

Input: two hap.py annotated output VCFs (samples ``TRUTH`` and ``QUERY``,
FORMAT fields ``BD``/``BK``) produced for the same query callset under two
configurations ``A`` and ``B``, plus each configuration's benchmark-region
BED. Output: one row per (side, allele) describing the verdict in A, the
verdict in B, the region class, and whether the verdict flipped.

Design rules (they mirror Atlas v1 and the S1 protocol draft):

* Decisions are kept raw and mapped with the same vocabulary as Atlas v1
  Phase 2C (TP/FP/FN/N/UNK/IGN, anything else -> OTHER). Nothing is coerced.
* Only TP/FP/FN are *core* verdicts. A change between two core verdicts is a
  ``FLIP``. A change involving a non-core value (e.g. UNK because the event
  is outside one benchmark region) is an ``ASSESSMENT_CHANGE``, never a flip.
* Events are linked across runs only by exact allele identity
  (assembly, contig, 1-based POS, REF, ALT), the Atlas v1 lookup-key rule.
  Anything that cannot be keyed exactly is ``UNRESOLVED``; nothing is
  inferred about representation equivalence.
* Flip rates are only meaningful where both configurations assess the
  position, so every row carries a region class and summaries are split by
  it. Region expansion is reported as scope change, not as a flip.
* Fail closed: malformed inputs raise ``VerdictFlipError``.

Pure Python (no pysam) so the unit tests run anywhere on tiny synthetic
fixtures; real data is processed only in approved cloud runners.
"""

from __future__ import annotations

import bisect
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

TOOL_VERSION = "s1-verdict-flip/0.4.0"
IDENTITY_RULE = "s1-gt-allele-exact/0.2.0"

SIDES = ("TRUTH", "QUERY")

# Same mapping as Atlas v1 Phase 2C (scripts/phase2/run_phase2c_actions.py).
DECISION_MAP = {
    "TP": "TP",
    "FP": "FP",
    "FN": "FN",
    "N": "N",
    "UNK": "UNK",
    "IGN": "IGN",
}
CORE_VERDICTS = frozenset({"TP", "FP", "FN"})

# Link states for a (side, allele key) across the two runs.
LINKED = "LINKED"
ONLY_A = "ONLY_A"
ONLY_B = "ONLY_B"
UNRESOLVED = "UNRESOLVED"
DUPLICATE = "DUPLICATE"

# Comparison status for linked events.
STABLE = "STABLE"
FLIP = "FLIP"
ASSESSMENT_CHANGE = "ASSESSMENT_CHANGE"
NOT_ASSESSED = "NOT_ASSESSED_BOTH"
NOT_COMPARABLE = "NOT_COMPARABLE"  # unlinked rows

# Region classes relative to the two benchmark-region sets.
SHARED = "SHARED"
A_ONLY_REGION = "A_ONLY_REGION"
B_ONLY_REGION = "B_ONLY_REGION"
BORDER = "BORDER"
OUTSIDE = "OUTSIDE"

_ALLELE_RE = re.compile(r"^[ACGTN]+$", re.IGNORECASE)

OUTPUT_COLUMNS = (
    "side",
    "allele_key",
    "link_state",
    "contig",
    "start_0based",
    "end_0based",
    "region_class",
    "raw_bd_a",
    "raw_bd_b",
    "verdict_a",
    "verdict_b",
    "raw_bk_a",
    "raw_bk_b",
    "status",
    "direction",
    "unresolved_reason",
)


class VerdictFlipError(ValueError):
    """Raised when an input violates the expected hap.py contract."""


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def _open_text(path: Path) -> Iterator[str]:
    opener = gzip.open if str(path).endswith((".gz", ".bgz")) else open
    with opener(path, "rt", encoding="utf-8") as handle:  # type: ignore[operator]
        yield from handle


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Regions:
    """Merged half-open intervals per contig, for fast containment tests."""

    def __init__(self, intervals: dict[str, list[tuple[int, int]]]):
        self._starts: dict[str, list[int]] = {}
        self._ends: dict[str, list[int]] = {}
        for contig, spans in intervals.items():
            merged: list[list[int]] = []
            for start, end in sorted(spans):
                if merged and start <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], end)
                else:
                    merged.append([start, end])
            self._starts[contig] = [s for s, _ in merged]
            self._ends[contig] = [e for _, e in merged]

    def covers(self, contig: str, start: int, end: int) -> bool:
        """True if [start, end) lies entirely inside one merged interval."""
        starts = self._starts.get(contig)
        if not starts:
            return False
        i = bisect.bisect_right(starts, start) - 1
        return i >= 0 and self._ends[contig][i] >= max(end, start + 1)

    def overlaps(self, contig: str, start: int, end: int) -> bool:
        starts = self._starts.get(contig)
        if not starts:
            return False
        end = max(end, start + 1)
        i = bisect.bisect_right(starts, end - 1) - 1
        return i >= 0 and self._ends[contig][i] > start


def read_regions(path: Path) -> Regions:
    """Read a BED file (0-based, half-open). Header/track lines are skipped."""
    intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for line_no, line in enumerate(_open_text(Path(path)), 1):
        if not line.strip() or line.startswith(("#", "track", "browser")):
            continue
        fields = line.rstrip("\n").split("\t")
        if len(fields) < 3:
            raise VerdictFlipError(f"{path}:{line_no}: BED line needs 3 columns")
        try:
            start, end = int(fields[1]), int(fields[2])
        except ValueError as exc:
            raise VerdictFlipError(f"{path}:{line_no}: non-integer BED coordinate") from exc
        if start < 0 or end < start:
            raise VerdictFlipError(f"{path}:{line_no}: invalid BED interval")
        intervals[fields[0]].append((start, end))
    return Regions(intervals)


@dataclass(frozen=True)
class SideCall:
    """One side (TRUTH or QUERY) of one hap.py record."""

    side: str
    contig: str
    start0: int
    end0: int
    allele_key: str | None  # None -> cannot be keyed exactly (UNRESOLVED)
    raw_bd: str
    raw_bk: str
    unresolved_reason: str = ""  # why allele_key is None; empty when keyed

    @property
    def verdict(self) -> str:
        return DECISION_MAP.get(self.raw_bd, "OTHER")


@dataclass
class RunCalls:
    label: str
    path: Path
    sha256: str
    calls: list[SideCall] = field(default_factory=list)


# Reasons a side cannot be keyed exactly (reported, never silently dropped).
GT_NO_ALT = "GT_NO_ALT"  # genotype carries no non-reference allele (e.g. 0/0, ./.)
GT_MULTI_ALT = "GT_MULTI_ALT"  # more than two distinct ALT alleles
GT_BAD_INDEX = "GT_BAD_INDEX"  # ALT index missing from the record
SPANNING_ALT = "SPANNING_ALT"  # a carried ALT is '*' (spanning deletion)
SYMBOLIC_ALT = "SYMBOLIC_ALT"  # a carried ALT is symbolic, e.g. <DEL> or a breakend
NON_ACGTN = "NON_ACGTN"  # REF or a carried ALT has characters other than ACGTN


def _carried_alleles(ref: str, alts: list[str], gt: str) -> tuple[list[str] | None, str]:
    """The ALT allele(s) this side's genotype carries, sorted, or (None, reason).

    One distinct ALT (e.g. 0/1, 1/1) or two (het-alt, e.g. 1/2) are keyable.
    """
    indices = {tok for tok in re.split(r"[/|]", gt) if tok not in (".", "0", "")}
    if not indices:
        return None, GT_NO_ALT
    if len(indices) > 2:
        return None, GT_MULTI_ALT
    try:
        carried = [alts[int(i) - 1] for i in indices]
    except (ValueError, IndexError):
        return None, GT_BAD_INDEX
    for alt in carried:
        if alt == "*":
            return None, SPANNING_ALT
        if alt.startswith("<") or "[" in alt or "]" in alt:
            return None, SYMBOLIC_ALT
        if not _ALLELE_RE.match(alt):
            return None, NON_ACGTN
    if not _ALLELE_RE.match(ref):
        return None, NON_ACGTN
    return sorted(a.upper() for a in carried), ""


def _unkeyed_reason(ref: str, alts: list[str], gt: str) -> str:
    return _carried_alleles(ref, alts, gt)[1]


def _side_allele_key(
    assembly: str, contig: str, pos: int, ref: str, alts: list[str], gt: str
) -> str | None:
    """Exact key for the allele(s) a side actually carries, or None.

    hap.py merges truth and query alleles into one record, so the record ALT
    list can hold alleles from both sides and ALT indices are not comparable
    between runs. The genotype tells us which ALT sequence(s) this side
    carries; the key uses the sequences, never the indices:

    - one distinct ALT (0/1, 1/1): ``ASM|contig|POS|REF|ALT``
    - het-alt (1/2): ``ASM|contig|POS|REF|ALT1,ALT2`` with the ALTs sorted,
      so one record-side stays one event (hap.py gives one verdict for it).

    Anything else (no ALT, more than two ALTs, '*', symbolic, non-ACGTN)
    returns None and is reported as UNRESOLVED with a reason.
    """
    carried, _reason = _carried_alleles(ref, alts, gt)
    if carried is None:
        return None
    return f"{assembly}|{contig}|{pos}|{ref.upper()}|{','.join(carried)}"


def read_happy_vcf(path: Path, label: str, assembly: str = "GRCh38") -> RunCalls:
    """Parse a hap.py annotated VCF into per-side calls.

    A side is recorded only where hap.py gave it a decision (BD not '.'):
    e.g. a truth-only record has a TRUTH call and no QUERY call.
    """
    path = Path(path)
    run = RunCalls(label=label, path=path, sha256=sha256_file(path))
    sample_index: dict[str, int] | None = None

    for line_no, line in enumerate(_open_text(path), 1):
        if line.startswith("##"):
            continue
        fields = line.rstrip("\n").split("\t")
        if line.startswith("#CHROM"):
            names = fields[9:]
            missing = [s for s in SIDES if s not in names]
            if missing:
                raise VerdictFlipError(f"{path}: hap.py samples missing: {missing}")
            sample_index = {s: 9 + names.index(s) for s in SIDES}
            continue
        if sample_index is None:
            raise VerdictFlipError(f"{path}:{line_no}: data before #CHROM header")
        if len(fields) < max(sample_index.values()) + 1:
            raise VerdictFlipError(f"{path}:{line_no}: too few columns")

        contig, pos_text, ref, alt_text, fmt = (
            fields[0], fields[1], fields[3], fields[4], fields[8]
        )
        try:
            pos = int(pos_text)
        except ValueError as exc:
            raise VerdictFlipError(f"{path}:{line_no}: non-integer POS") from exc
        keys = fmt.split(":")
        if "BD" not in keys or "GT" not in keys:
            raise VerdictFlipError(f"{path}:{line_no}: FORMAT lacks GT/BD")
        alts = [] if alt_text == "." else alt_text.split(",")
        start0 = pos - 1  # VCF is 1-based; registry coordinates are 0-based half-open
        end0 = start0 + len(ref)

        for side in SIDES:
            values = dict(zip(keys, fields[sample_index[side]].split(":")))
            raw_bd = values.get("BD", ".")
            if raw_bd in (".", ""):
                continue
            gt = values.get("GT", ".")
            key = _side_allele_key(assembly, contig, pos, ref, alts, gt)
            run.calls.append(
                SideCall(
                    side=side,
                    contig=contig,
                    start0=start0,
                    end0=end0,
                    allele_key=key,
                    raw_bd=raw_bd,
                    raw_bk=values.get("BK", "."),
                    unresolved_reason="" if key is not None else _unkeyed_reason(ref, alts, gt),
                )
            )

    if sample_index is None:
        raise VerdictFlipError(f"{path}: no #CHROM header found")
    return run


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------


def _region_class(regions_a: Regions, regions_b: Regions, contig: str, s: int, e: int) -> str:
    in_a = regions_a.covers(contig, s, e)
    in_b = regions_b.covers(contig, s, e)
    if in_a and in_b:
        return SHARED
    if in_a and not regions_b.overlaps(contig, s, e):
        return A_ONLY_REGION
    if in_b and not regions_a.overlaps(contig, s, e):
        return B_ONLY_REGION
    if regions_a.overlaps(contig, s, e) or regions_b.overlaps(contig, s, e):
        return BORDER
    return OUTSIDE


def _status(verdict_a: str, verdict_b: str) -> str:
    core_a, core_b = verdict_a in CORE_VERDICTS, verdict_b in CORE_VERDICTS
    if core_a and core_b:
        return STABLE if verdict_a == verdict_b else FLIP
    if not core_a and not core_b:
        return STABLE if verdict_a == verdict_b else NOT_ASSESSED
    return ASSESSMENT_CHANGE


def _index(run: RunCalls) -> tuple[dict[tuple[str, str], SideCall], set[tuple[str, str]], list[SideCall]]:
    """Index calls by (side, key); collect duplicate keys and unkeyable calls."""
    by_key: dict[tuple[str, str], SideCall] = {}
    duplicates: set[tuple[str, str]] = set()
    unkeyed: list[SideCall] = []
    for call in run.calls:
        if call.allele_key is None:
            unkeyed.append(call)
            continue
        key = (call.side, call.allele_key)
        if key in by_key:
            duplicates.add(key)
        else:
            by_key[key] = call
    return by_key, duplicates, unkeyed


def _contig_sort_key(contig: str) -> tuple[int, int, str]:
    bare = contig[3:] if contig.lower().startswith("chr") else contig
    if bare.isdigit():
        return (0, int(bare), "")
    return (1, {"X": 0, "Y": 1, "M": 2, "MT": 2}.get(bare.upper(), 9), bare)


def _row(side, key, link, call_a, call_b, region) -> dict[str, object]:
    ref_call = call_a or call_b
    va = call_a.verdict if call_a else ""
    vb = call_b.verdict if call_b else ""
    status = _status(va, vb) if link == LINKED else NOT_COMPARABLE
    return {
        "side": side,
        "allele_key": key or "",
        "link_state": link,
        "contig": ref_call.contig,
        "start_0based": ref_call.start0,
        "end_0based": ref_call.end0,
        "region_class": region,
        "raw_bd_a": call_a.raw_bd if call_a else "",
        "raw_bd_b": call_b.raw_bd if call_b else "",
        "verdict_a": va,
        "verdict_b": vb,
        "raw_bk_a": call_a.raw_bk if call_a else "",
        "raw_bk_b": call_b.raw_bk if call_b else "",
        "status": status,
        "direction": f"{va}->{vb}" if status == FLIP else "",
        "unresolved_reason": ref_call.unresolved_reason if link == UNRESOLVED else "",
    }


def compare_runs(
    run_a: RunCalls, run_b: RunCalls, regions_a: Regions, regions_b: Regions
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Compare two runs. Returns (rows, summary); rows are deterministically sorted."""
    idx_a, dup_a, unkeyed_a = _index(run_a)
    idx_b, dup_b, unkeyed_b = _index(run_b)
    duplicates = dup_a | dup_b

    rows: list[dict[str, object]] = []
    for key in sorted(set(idx_a) | set(idx_b)):
        side, allele_key = key
        call_a, call_b = idx_a.get(key), idx_b.get(key)
        if key in duplicates:
            link = DUPLICATE  # fail closed: an allele seen twice in one run is not linked
        elif call_a and call_b:
            link = LINKED
        elif call_a:
            link = ONLY_A
        else:
            link = ONLY_B
        ref_call = call_a or call_b
        region = _region_class(regions_a, regions_b, ref_call.contig, ref_call.start0, ref_call.end0)
        rows.append(_row(side, allele_key, link, call_a, call_b, region))

    for label, unkeyed in (("A", unkeyed_a), ("B", unkeyed_b)):
        for call in unkeyed:
            region = _region_class(regions_a, regions_b, call.contig, call.start0, call.end0)
            rows.append(
                _row(call.side, None, UNRESOLVED, call if label == "A" else None,
                     call if label == "B" else None, region)
            )

    rows.sort(key=lambda r: (
        _contig_sort_key(str(r["contig"])), r["start_0based"], r["end_0based"],
        r["side"], r["allele_key"], r["link_state"], r["raw_bd_a"], r["raw_bd_b"],
    ))
    return rows, summarize(rows, run_a, run_b)


# Attribution categories: where each run's verdicts come from, relative to the other run.
SAME_VERDICT = "SAME_VERDICT"  # SHARED region, linked, same verdict in both runs
NEWLY_ASSESSED = "NEWLY_ASSESSED"  # SHARED region, linked, the other run gave a non-core decision
EVENT_ONLY_IN_RUN = "EVENT_ONLY_IN_RUN"  # SHARED region, the event exists only in this run
REGION_ONLY_IN_RUN = "REGION_ONLY_IN_RUN"  # inside this run's regions only
BORDER_OR_OUTSIDE = "BORDER_OR_OUTSIDE"  # straddles a boundary, or outside both region sets
ATTRIBUTED_VERDICTS = ("TP", "FP", "FN")


def attribute(rows: Iterable[dict[str, object]]) -> dict[str, dict[str, dict[str, int]]]:
    """Decompose each run's TP/FP/FN counts by where they come from.

    For run X (A or B) and verdict v, every row whose X-side verdict is v is
    put in exactly one category, so the categories sum to that run's total:
    SAME_VERDICT, FLIP_FROM_<other verdict>, NEWLY_ASSESSED,
    EVENT_ONLY_IN_RUN, REGION_ONLY_IN_RUN, BORDER_OR_OUTSIDE, UNRESOLVED or
    DUPLICATE. This is what separates "the benchmark re-judged the same
    calls" from "the benchmark covers new regions or new truth variants".
    """
    out: dict[str, dict[str, dict[str, int]]] = {}
    for run, mine, other, own_region in (
        ("A", "verdict_a", "verdict_b", A_ONLY_REGION),
        ("B", "verdict_b", "verdict_a", B_ONLY_REGION),
    ):
        per_side: dict[str, dict[str, int]] = {}
        for r in rows:
            v = str(r[mine])
            if v not in ATTRIBUTED_VERDICTS:
                continue
            link, region, vo = str(r["link_state"]), str(r["region_class"]), str(r[other])
            if link in (UNRESOLVED, DUPLICATE):
                cat = link
            elif region == SHARED and link == LINKED:
                if vo == v:
                    cat = SAME_VERDICT
                elif vo in CORE_VERDICTS:
                    cat = f"FLIP_FROM_{vo}"
                else:
                    cat = NEWLY_ASSESSED
            elif region == SHARED:
                cat = EVENT_ONLY_IN_RUN
            elif region == own_region:
                cat = REGION_ONLY_IN_RUN
            else:
                cat = BORDER_OR_OUTSIDE
            bucket = per_side.setdefault(f"{r['side']}:{v}", {})
            bucket[cat] = bucket.get(cat, 0) + 1
        out[run] = {k: dict(sorted(v.items())) for k, v in sorted(per_side.items())}
    return out


def summarize(rows: Iterable[dict[str, object]], run_a: RunCalls, run_b: RunCalls) -> dict[str, object]:
    """Counts by side x region x link/status, and SHARED-region flip rates.

    The flip rate denominator is LINKED events whose verdicts are core
    (TP/FP/FN) in both runs, inside the SHARED region, per side.
    """
    rows = list(rows)
    unresolved: Counter[tuple[str, str, str, str, str]] = Counter()
    for r in rows:
        if r["link_state"] == UNRESOLVED:
            run_label = "A" if r["raw_bd_a"] else "B"
            unresolved[(str(r["side"]), str(r["region_class"]), run_label,
                        str(r["unresolved_reason"]), str(r["raw_bd_a"] or r["raw_bd_b"]))] += 1
    counts: Counter[tuple[str, str, str, str]] = Counter()
    directions: Counter[tuple[str, str]] = Counter()
    for r in rows:
        counts[(str(r["side"]), str(r["region_class"]), str(r["link_state"]), str(r["status"]))] += 1
        if r["status"] == FLIP and r["region_class"] == SHARED:
            directions[(str(r["side"]), str(r["direction"]))] += 1

    core_linked: Counter[str] = Counter(
        str(r["side"]) for r in rows
        if r["region_class"] == SHARED and r["link_state"] == LINKED
        and r["verdict_a"] in CORE_VERDICTS and r["verdict_b"] in CORE_VERDICTS
    )
    flip_rate: dict[str, dict[str, object]] = {}
    for side in SIDES:
        denominator = core_linked[side]
        flips = sum(n for (s, _d), n in directions.items() if s == side)
        flip_rate[side] = {
            "flips": flips,
            "core_linked_events": denominator,
            "rate": (flips / denominator) if denominator else None,
        }

    return {
        "tool_version": TOOL_VERSION,
        "identity_rule": IDENTITY_RULE,
        "inputs": {
            "A": {"label": run_a.label, "path_name": run_a.path.name, "sha256": run_a.sha256},
            "B": {"label": run_b.label, "path_name": run_b.path.name, "sha256": run_b.sha256},
        },
        "shared_region_flip_rate": flip_rate,
        "shared_region_flip_directions": {
            f"{side}:{direction}": n for (side, direction), n in sorted(directions.items())
        },
        "counts": [
            {"side": s, "region_class": reg, "link_state": link, "status": st, "n": n}
            for (s, reg, link, st), n in sorted(counts.items())
        ],
        "attribution": attribute(rows),
        "unresolved_reasons": [
            {"side": s, "region_class": reg, "run": run_label, "reason": reason, "raw_bd": bd, "n": n}
            for (s, reg, run_label, reason, bd), n in sorted(unresolved.items())
        ],
        "notes": [
            "Comparator-relative observations; not biological truth or a caller ranking.",
            "FLIP counts only core TP/FP/FN changes; region-driven changes are ASSESSMENT_CHANGE.",
        ],
    }


def write_outputs(rows: list[dict[str, object]], summary: dict[str, object], out_dir: Path) -> dict[str, str]:
    """Write events.tsv and summary.json deterministically; return their SHA-256."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    events = out_dir / "events.tsv"
    with open(events, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\t".join(OUTPUT_COLUMNS) + "\n")
        for r in rows:
            handle.write("\t".join(str(r[c]) for c in OUTPUT_COLUMNS) + "\n")
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"events.tsv": sha256_file(events), "summary.json": sha256_file(summary_path)}
