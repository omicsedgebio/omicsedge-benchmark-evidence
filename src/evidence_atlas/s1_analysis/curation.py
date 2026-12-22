"""Q4 blinded curation and H5 (protocol v1.0 section 8.4).

Sample: a simple random sample of 200 from the pool of query-side Q1 flips
(HG002, chromosomes 1-10, non-held-out callsets), seed 20261224.

How the seed is used (implementation detail, fixed here before any draw):
1. The pool is sorted by (submission_id, chromosome number, start, allele_key)
   so its order does not depend on file or download order.
2. ``rng = random.Random(20261224)``; ``rng.sample(pool, 200)`` is the sample,
   in draw order; case ids C001..C200 follow draw order.
3. The same ``rng`` then decides, per case in id order, whether the v4.2.1
   verdict is shown as X (``rng.random() < 0.5``) or as Y.
Re-review: ``random.Random(20261225)``: ``sample`` of 40 case ids (sorted
first), then that rng shuffles their presentation order and re-randomises
X/Y, so the second pass is not a copy of the first sheet. Ids R01..R40.

The curator sheet never shows truth-version names, the callset or the
direction; the key file maps cases back and must stay unopened until
labels are final. Its sha256 is published with the sheet as a commitment.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from datetime import date
from pathlib import Path

from evidence_atlas.s1_analysis.constants import (
    CURATION_N, CURATION_SEED, H5_WILSON_LOWER_THRESHOLD, REREVIEW_MIN_DAYS, REREVIEW_N,
    REREVIEW_SEED,
)
from evidence_atlas.s1_analysis.stats import cohen_kappa, wilson_interval

LABELS = ("X", "Y", "unsure")
SHEET_COLUMNS = ("case_id", "contig", "start_1based", "end_1based", "ref", "alt", "verdict_X",
                 "verdict_Y", "igv_locus", "label", "note")


class CurationError(ValueError):
    pass


def _contig_number(contig: str) -> int:
    return int(contig.removeprefix("chr"))


def _pool_sort_key(r: dict) -> tuple:
    return (r["submission_id"], _contig_number(r["contig"]), int(r["start_0based"]), r["allele_key"])


def draw(pool: list[dict]) -> list[dict]:
    if len(pool) < CURATION_N:
        raise CurationError(f"pool has {len(pool)} flips, fewer than {CURATION_N}")
    ordered = sorted(pool, key=_pool_sort_key)
    rng = random.Random(CURATION_SEED)
    sample = rng.sample(ordered, CURATION_N)
    cases = []
    for i, r in enumerate(sample, start=1):
        cases.append({"case_id": f"C{i:03d}", "row": r})
    for c in cases:
        c["v421_is_X"] = rng.random() < 0.5
    return cases


def _sheet_row(case_id: str, r: dict, v421_is_x: bool) -> dict:
    parts = r["allele_key"].split("|")
    start1 = int(r["start_0based"]) + 1
    end1 = int(r["end_0based"])
    a, b = r["verdict_a"], r["verdict_b"]  # a = v4.2.1, b = v5.0q
    x, y = (a, b) if v421_is_x else (b, a)
    pad = 50
    return {"case_id": case_id, "contig": r["contig"], "start_1based": start1, "end_1based": end1,
            "ref": parts[3], "alt": parts[4], "verdict_X": x, "verdict_Y": y,
            "igv_locus": f"{r['contig']}:{max(1, start1 - pad)}-{end1 + pad}", "label": "", "note": ""}


def rereview(cases: list[dict]) -> list[dict]:
    rng = random.Random(REREVIEW_SEED)
    chosen = rng.sample(sorted(c["case_id"] for c in cases), REREVIEW_N)
    rng.shuffle(chosen)
    by_id = {c["case_id"]: c for c in cases}
    out = []
    for i, cid in enumerate(chosen, start=1):
        out.append({"case_id": f"R{i:02d}", "original_case_id": cid, "row": by_id[cid]["row"],
                    "v421_is_X": rng.random() < 0.5})
    return out


def _write_sheet(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=SHEET_COLUMNS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)


def build_package(pool: list[dict], out_dir: Path) -> dict:
    """Write the curator sheets and the sealed key; return the manifest."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = draw(pool)
    rr = rereview(cases)
    first = sorted((_sheet_row(c["case_id"], c["row"], c["v421_is_X"]) for c in cases),
                   key=lambda r: r["case_id"])
    second = [_sheet_row(c["case_id"], c["row"], c["v421_is_X"]) for c in rr]
    _write_sheet(out_dir / "curation_sheet_first_pass.tsv", first)
    _write_sheet(out_dir / "curation_sheet_rereview.tsv", second)
    key = {"first_pass": {c["case_id"]: {"X": "v4.2.1" if c["v421_is_X"] else "v5.0q",
                                         "Y": "v5.0q" if c["v421_is_X"] else "v4.2.1",
                                         **c["row"]} for c in cases},
           "rereview": {c["case_id"]: {"original_case_id": c["original_case_id"],
                                       "X": "v4.2.1" if c["v421_is_X"] else "v5.0q",
                                       "Y": "v5.0q" if c["v421_is_X"] else "v4.2.1"} for c in rr}}
    key_bytes = (json.dumps(key, indent=2, sort_keys=True) + "\n").encode()
    (out_dir / "curation_key.SEALED.json").write_bytes(key_bytes)
    manifest = {"section": "8.4", "pool_size": len(pool), "sample_size": CURATION_N,
                "seed": CURATION_SEED, "rereview_size": REREVIEW_N, "rereview_seed": REREVIEW_SEED,
                "rereview_min_days": REREVIEW_MIN_DAYS,
                "key_sha256": hashlib.sha256(key_bytes).hexdigest(),
                "pool_by_submission": _count(pool, "submission_id"),
                "pool_by_contig": _count(pool, "contig")}
    (out_dir / "curation_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def _count(rows: list[dict], field: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        out[r[field]] = out.get(r[field], 0) + 1
    return dict(sorted(out.items()))


def read_labels(path: Path) -> dict[str, str]:
    labels = {}
    with Path(path).open(newline="") as handle:
        for r in csv.DictReader(handle, delimiter="\t"):
            lab = (r.get("label") or "").strip()
            if lab not in LABELS:
                raise CurationError(f"{r['case_id']}: label {lab!r} is not one of {LABELS}")
            labels[r["case_id"]] = lab
    return labels


def _to_version(label: str, mapping: dict) -> str:
    return "unsure" if label == "unsure" else mapping[label]


def score(first_labels: dict[str, str], rereview_labels: dict[str, str] | None, key: dict,
          first_pass_date: date | None = None, rereview_date: date | None = None) -> dict:
    """H5: proportion of decidable cases supporting the v5.0q verdict, Wilson
    95% interval, supported if the lower bound > 50%. Unsure cases are
    reported, never dropped from the table (only from the H5 denominator)."""
    fk = key["first_pass"]
    if set(first_labels) != set(fk):
        raise CurationError("first-pass labels do not cover exactly the 200 cases")
    versions = {cid: _to_version(lab, fk[cid]) for cid, lab in first_labels.items()}
    decidable = [v for v in versions.values() if v != "unsure"]
    k = sum(v == "v5.0q" for v in decidable)
    w = wilson_interval(k, len(decidable))
    supported = w["lower"] is not None and w["lower"] > H5_WILSON_LOWER_THRESHOLD
    out = {"id": "H5", "role": "secondary", "cases": len(versions),
           "supports_v5.0q": k, "supports_v4.2.1": len(decidable) - k,
           "unsure": len(versions) - len(decidable), "wilson_95": w,
           "threshold_lower": H5_WILSON_LOWER_THRESHOLD, "supported": supported,
           "verdict": "SUPPORTED" if supported else "NOT_SUPPORTED",
           "limitation": "Single curator (Priyansh Pathak)."}
    if rereview_labels is not None:
        rk = key["rereview"]
        if set(rereview_labels) != set(rk):
            raise CurationError("re-review labels do not cover exactly the 40 cases")
        if first_pass_date and rereview_date and (rereview_date - first_pass_date).days < REREVIEW_MIN_DAYS:
            raise CurationError(f"re-review must be at least {REREVIEW_MIN_DAYS} days after the first pass")
        a = [versions[rk[r]["original_case_id"]] for r in sorted(rk)]
        b = [_to_version(rereview_labels[r], rk[r]) for r in sorted(rk)]
        out["rereview"] = {"cases": len(rk), "kappa": cohen_kappa(a, b),
                           "first_pass_date": first_pass_date.isoformat() if first_pass_date else None,
                           "rereview_date": rereview_date.isoformat() if rereview_date else None}
    return out
