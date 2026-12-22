"""Synthetic job records shaped like run_s1_job.py output (no real data)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / "config/s1/genome.json"

ROW_COLUMNS = ("side", "allele_key", "link_state", "contig", "start_0based", "end_0based",
               "region_class", "raw_bd_a", "raw_bd_b", "verdict_a", "verdict_b", "raw_bk_a",
               "raw_bk_b", "status", "direction", "unresolved_reason")


def rate(f, n):
    return {"flips": f, "core_linked_events": n, "rate": f / n if n else None}


def comparison_block(q=(10, 10000), t=(5, 10000), contexts=None, h1=None, breakdown=None):
    contexts = contexts or {}
    h1 = h1 or {"DIFFICULT": (8, 2000), "NON_DIFFICULT": (2, 8000)}
    rates = {f"context:{k}": {"QUERY": rate(*v), "TRUTH": rate(*v)} for k, v in contexts.items()}
    rates.update({f"h1:{k}": {"QUERY": rate(*v), "TRUTH": rate(*v)} for k, v in h1.items()})
    block = {
        "shared_region_flip_rate": {"QUERY": rate(*q), "TRUTH": rate(*t)},
        "contexts": {"rates": rates},
        "shared_region_flip_directions": {"QUERY:FP->TP": q[0]},
        "link_counts": {"QUERY:SHARED:LINKED": q[1]},
        "counts": [{"side": "QUERY", "region_class": "SHARED", "link_state": "LINKED", "status": "FLIP", "n": q[0]}],
        "unresolved_reasons": [{"side": "QUERY", "region_class": "OUTSIDE", "run": "A", "reason": "GT_NO_ALT",
                                "raw_bd": "UNK", "n": 3}],
        "attribution": {"A": {"QUERY:FP": {"FLIP_FROM_TP": 1, "SAME_VERDICT": 9}},
                        "B": {"QUERY:FP": {"SAME_VERDICT": 9}}},
    }
    if breakdown is not None:
        block["engine_breakdown"] = breakdown
    return block


def make_summary(sample, sid, *, merged=None, mode="confirmatory", run_id="111", git_sha="abc",
                 config_sha=None, contigs=("chr1", "chr2"), status="S1_JOB_PASS", happy_counts=None,
                 excluded=None):
    from evidence_atlas.s1_analysis.collect import sha256_file

    per_contig = {c: {"status": "COMPARED", "non_acgt_ref_removed": {"query": 1, "truth:v4.2.1": 0}}
                  for c in contigs}
    for c, reason in (excluded or {}).items():
        per_contig[c] = {"status": reason}
        if reason == "EXCLUDED_ENGINE_ERROR":
            per_contig[c].update({"engine": "hap.py", "truth": "v4.2.1", "error": "Error: ALT same as REF"})
    return {
        "mode": mode, "run_id": run_id, "git_sha": git_sha,
        "config_sha256": config_sha or sha256_file(CONFIG),
        "sample": sample, "submission_id": sid, "status": status,
        "per_contig": per_contig, "contigs_compared": list(contigs),
        "contigs_excluded": dict(excluded or {}),
        "merged": merged if merged is not None else {}, "happy_counts": happy_counts or {},
    }


def write_job(root: Path, summary: dict) -> Path:
    d = root / summary["sample"] / summary["submission_id"]
    d.mkdir(parents=True, exist_ok=True)
    p = d / "job_summary.json"
    p.write_text(json.dumps(summary))
    return p


def write_rows(path: Path, rows: list[dict], comparison: str | None = None) -> None:
    cols = (("comparison",) if comparison else ()) + ROW_COLUMNS
    with gzip.open(path, "wt") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            full = {c: "" for c in ROW_COLUMNS} | r
            if comparison:
                full["comparison"] = r.get("comparison", comparison)
            fh.write("\t".join(str(full[c]) for c in cols) + "\n")
