#!/usr/bin/env python3
"""S1 confirmatory analysis, in protocol order (docs/s1/protocol_v1.0.md).

Subcommands, run by .github/workflows/analysis_s1_confirmatory.yml:

  extract          one job artifact dir -> job_summary.json, type_counts.json and
                   (HG002, chr1-10, non-held-out only) curation_pool.json; row
                   files are read here and not kept
  fetch-challenge  download the challenge extended.csv files, sha256-checked
  gate             reproduction gate (section 8.1) -> gate.json
  analyze          H2, H1, H3 and descriptive tables (sections 3, 8.2, 8.3);
                   refused unless gate.json says GATE_PASS, or a gate deviation
                   id is given that is already logged in protocol section 13
  curation         draw the Q4 sample and write the blinded sheets (section 8.4)
  score-curation   H5 and re-review kappa from the curator's labels

Event-row work runs in GitHub Actions only (project rule).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from evidence_atlas.s1_analysis import ANALYSIS_VERSION  # noqa: E402
from evidence_atlas.s1_analysis.collect import collect, sha256_file  # noqa: E402
from evidence_atlas.s1_analysis.curation import build_package, read_labels, score  # noqa: E402
from evidence_atlas.s1_analysis.descriptive import all_descriptive, read_technology_labels  # noqa: E402
from evidence_atlas.s1_analysis.gate import reproduction_gate  # noqa: E402
from evidence_atlas.s1_analysis.hypotheses import (  # noqa: E402
    confirmatory_pool, h1, h2, h3, h3_sensitivity_excluding_split_het_alt,
)
from evidence_atlas.s1_analysis.rows import (  # noqa: E402
    aggregate_type_counts, curation_pool_rows, job_type_counts,
)

DEFAULT_CONFIG = REPO_ROOT / "config/s1/genome.json"
PROTOCOL = REPO_ROOT / "docs/s1/protocol_v1.0.md"
TECH_LABELS = REPO_ROOT / "data/s1/technology_labels.tsv"


def _clean(o):
    """JSON-safe: +inf (an unbounded ratio) becomes the string "inf"."""
    if isinstance(o, float) and math.isinf(o):
        return "inf" if o > 0 else "-inf"
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_clean(obj), indent=2, sort_keys=True, allow_nan=False) + "\n")


def load_cfg(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def summary_paths(root: Path) -> list[Path]:
    return sorted(Path(root).rglob("job_summary.json"))


def cmd_extract(a) -> int:
    cfg = load_cfg(a.config)
    src, out = Path(a.job_dir), Path(a.out_dir)
    s = json.loads((src / "job_summary.json").read_text())
    dest = out / s["sample"] / s["submission_id"]
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "job_summary.json", dest / "job_summary.json")
    write_json(dest / "type_counts.json", job_type_counts(src))
    if s["sample"] == "HG002" and (src / "flips.tsv.gz").exists():
        ml = cfg["follow_up_ml"]
        pool = curation_pool_rows(src / "flips.tsv.gz", s["submission_id"],
                                  set(ml["split"]["train"]), set(ml["held_out_submissions"]["selected"]))
        write_json(dest / "curation_pool.json", pool)
    print(f"EXTRACTED {s['sample']} {s['submission_id']} {s.get('status')}")
    return 0


def _download(url: str, dest: Path, tries: int = 6) -> None:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "s1-analysis"})
            with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
                shutil.copyfileobj(r, fh)
            return
        except Exception as exc:  # retried; the sha256 check below is the real guard
            if i == tries - 1:
                raise
            print(f"retry {url}: {exc}", file=sys.stderr)
            time.sleep(15 * (i + 1))


def cmd_fetch_challenge(a) -> int:
    cfg = load_cfg(a.config)
    out = Path(a.out_dir)
    for sample in a.samples:
        for sid, meta in sorted(cfg["samples"][sample]["challenge_results"].items()):
            dest = out / sample / f"{sid}.extended.csv"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not (dest.exists() and sha256_file(dest) == meta["sha256"]):
                _download(meta["url"], dest)
                time.sleep(a.pause)
            got = sha256_file(dest)
            if got != meta["sha256"]:
                raise SystemExit(f"sha256 mismatch for {sample} {sid}: {got}")
    print("CHALLENGE_RESULTS_FETCHED")
    return 0


def _challenge_paths(root: Path, samples) -> dict[str, dict[str, Path]]:
    return {s: {p.name.split(".")[0]: p for p in sorted((root / s).glob("*.extended.csv"))}
            for s in samples if (root / s).exists()}


def cmd_gate(a) -> int:
    cfg = load_cfg(a.config)
    coll = collect(summary_paths(a.jobs_dir), cfg, sha256_file(a.config))
    manifest = coll.manifest()
    write_json(Path(a.out_dir) / "collection.json", manifest)
    if manifest["stop_rule_triggered"]:
        print("STOP_RULE_TRIGGERED: more than 10% of jobs failed mechanically (protocol section 10)")
        return 2
    g = reproduction_gate(coll, _challenge_paths(Path(a.challenge_dir), ("HG002", "HG003", "HG004")))
    g["analysis_version"] = ANALYSIS_VERSION
    write_json(Path(a.out_dir) / "gate.json", g)
    print(g["status"])
    return 0 if g["status"] == "GATE_PASS" else 1


def gate_deviation_logged(dev_id: str, protocol_text: str) -> bool:
    """A gate-failure override is valid only if ``dev_id`` (e.g. D9) is a row of
    the protocol's section 13 deviation table that mentions the gate."""
    m = re.search(r"## 13\..*?(?=\n## )", protocol_text, flags=re.S)
    if not m:
        return False
    for line in m.group(0).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0].strip("*") == dev_id and "gate" in line.lower():
            return True
    return False


def gate_allows(gate: dict, deviation: str | None) -> bool:
    """Section 8.1: nothing after the gate runs unless it passed, or its
    failure is already logged as a deviation in protocol section 13."""
    if gate.get("status") == "GATE_PASS":
        return True
    if deviation and gate_deviation_logged(deviation, PROTOCOL.read_text()):
        return True
    print("REFUSED: the reproduction gate did not pass and no logged gate deviation was given")
    return False


def cmd_analyze(a) -> int:
    cfg = load_cfg(a.config)
    out = Path(a.out_dir)
    gate = json.loads(Path(a.gate).read_text())
    if not gate_allows(gate, a.gate_deviation):
        return 3
    coll = collect(summary_paths(a.jobs_dir), cfg, sha256_file(a.config))
    pool = confirmatory_pool(coll)
    results = {
        "analysis_version": ANALYSIS_VERSION, "protocol": "docs/s1/protocol_v1.0.md",
        "run_id": coll.run_id, "git_sha": coll.git_sha, "config_sha256": coll.config_sha256,
        "gate_status": gate.get("status"), "gate_deviation": a.gate_deviation,
        "pool": {"sample": "HG002", "callsets": len(pool), "planned": 62},
        "hypotheses": {"H2": h2(pool), "H1": h1(pool), "H3": h3(pool)},
        "sensitivity": {"H3_excluding_split_het_alt": h3_sensitivity_excluding_split_het_alt(pool)},
        "multiplicity": "H2 is the single primary outcome; H1 and H3 are secondary, uncorrected.",
    }
    write_json(out / "hypotheses.json", results)
    write_json(out / "descriptive.json", all_descriptive(coll, read_technology_labels(TECH_LABELS)))
    types = {}
    for sample in ("HG002", "HG003", "HG004"):
        per_job = {}
        for j in coll.passed(sample):
            p = j.path.parent / "type_counts.json"
            if p.exists():
                per_job[j.submission_id] = json.loads(p.read_text())
        if per_job:
            types[sample] = aggregate_type_counts(per_job)
    write_json(out / "variant_types.json", types)
    print("ANALYSIS_WRITTEN H2=" + results["hypotheses"]["H2"]["verdict"].split()[0])
    return 0


def cmd_curation(a) -> int:
    if not gate_allows(json.loads(Path(a.gate).read_text()), a.gate_deviation):
        return 3
    cfg = load_cfg(a.config)
    coll = collect(summary_paths(a.jobs_dir), cfg, sha256_file(a.config))
    held_out = set(cfg["follow_up_ml"]["held_out_submissions"]["selected"])
    train = set(cfg["follow_up_ml"]["split"]["train"])
    pool = []
    for j in coll.passed("HG002"):
        if j.submission_id in held_out:
            continue
        p = j.path.parent / "curation_pool.json"
        if not p.exists():
            raise SystemExit(f"missing curation pool for {j.submission_id}")
        rows = json.loads(p.read_text())
        bad = [r for r in rows if r["contig"] not in train]
        if bad:
            raise SystemExit(f"{j.submission_id}: pool rows outside chr1-10")
        pool.extend(rows)
    m = build_package(pool, Path(a.out_dir))
    print(f"CURATION_PACKAGE pool={m['pool_size']} key_sha256={m['key_sha256']}")
    return 0


def cmd_score(a) -> int:
    key = json.loads(Path(a.key).read_text())
    first = read_labels(a.first_pass)
    second = read_labels(a.rereview) if a.rereview else None
    result = score(first, second, key,
                   date.fromisoformat(a.first_pass_date) if a.first_pass_date else None,
                   date.fromisoformat(a.rereview_date) if a.rereview_date else None)
    write_json(Path(a.out), result)
    print("H5", result["verdict"])
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--job-dir", required=True)
    e.add_argument("--out-dir", required=True)
    e.add_argument("--config", default=DEFAULT_CONFIG)
    f = sub.add_parser("fetch-challenge")
    f.add_argument("--out-dir", required=True)
    f.add_argument("--samples", nargs="+", default=["HG003", "HG004", "HG002"])
    f.add_argument("--pause", type=float, default=1.0)
    f.add_argument("--config", default=DEFAULT_CONFIG)
    g = sub.add_parser("gate")
    g.add_argument("--jobs-dir", required=True)
    g.add_argument("--challenge-dir", required=True)
    g.add_argument("--out-dir", required=True)
    g.add_argument("--config", default=DEFAULT_CONFIG)
    an = sub.add_parser("analyze")
    an.add_argument("--jobs-dir", required=True)
    an.add_argument("--gate", required=True)
    an.add_argument("--out-dir", required=True)
    an.add_argument("--gate-deviation", default=None)
    an.add_argument("--config", default=DEFAULT_CONFIG)
    c = sub.add_parser("curation")
    c.add_argument("--jobs-dir", required=True)
    c.add_argument("--gate", required=True)
    c.add_argument("--out-dir", required=True)
    c.add_argument("--gate-deviation", default=None)
    c.add_argument("--config", default=DEFAULT_CONFIG)
    s = sub.add_parser("score-curation")
    s.add_argument("--key", required=True)
    s.add_argument("--first-pass", required=True)
    s.add_argument("--rereview")
    s.add_argument("--first-pass-date")
    s.add_argument("--rereview-date")
    s.add_argument("--out", required=True)
    a = p.parse_args(argv)
    return {"extract": cmd_extract, "fetch-challenge": cmd_fetch_challenge, "gate": cmd_gate,
            "analyze": cmd_analyze, "curation": cmd_curation, "score-curation": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
