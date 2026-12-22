#!/usr/bin/env python3
"""Build the S1 genome-wide config from the NIST mds2-2336 record (metadata only).

Two steps, both deterministic:

1. ``--record <record.json>``: extract the 192 submission VCF entries
   (ID, sample, URL, size, sha256) from a saved copy of the NIST record
   (https://data.nist.gov/rmm/records/mds2-2336) into
   ``data/s1/source/nist_submission_files.tsv``. The record JSON itself is
   not kept (it carries changing usage metrics); the TSV is the snapshot.
2. Build ``config/s1/genome.json`` from that TSV plus the pinned reference,
   truths, contexts and engines of ``config/s1/chr20_pilot.json``.

HG002 entries must match the pilot config exactly. ES3XW and J04SL are
excluded from HG002 (identical HG002 files; protocol section 16).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "data" / "s1" / "source" / "nist_submission_files.tsv"
RESULTS_SNAPSHOT = ROOT / "data" / "s1" / "source" / "nist_challenge_results_files.tsv"
PILOT = ROOT / "config" / "s1" / "chr20_pilot.json"
OUT = ROOT / "config" / "s1" / "genome.json"
SAMPLES = ("HG002", "HG003", "HG004")
FILE_RE = re.compile(r"^submission_vcfs/(\w+)/\1_(HG00[234])\.vcf\.gz$")
RESULTS_RE = re.compile(r"^benchmarking_results/(\w+)/\1_(HG00[234])\.extended\.csv$")
GIAB = "https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio"
PARENT_DIRS = {"HG003": "HG003_NA24149_father", "HG004": "HG004_NA24143_mother"}
HG002_EXCLUDED = {"ES3XW": "EXCLUDED_ARCHIVE_INTEGRITY", "J04SL": "EXCLUDED_ARCHIVE_INTEGRITY"}
CONTIGS = [f"chr{i}" for i in range(1, 23) if i != 20]
# Set to "frozen" only in the owner-approved freeze commit (protocol v1.0, header).
STAGE = "frozen"
# Follow-up ML study split (protocol draft section 8.3, fixed in the S1 freeze).
ML_SPLIT = {
    "train": [f"chr{i}" for i in range(1, 11)],
    "validation": [f"chr{i}" for i in range(11, 17)],
    "test": ["chr17", "chr18", "chr19", "chr21", "chr22"],
}
# A separate seed from the pilot draw (20261222): reusing it makes random.sample pick the same
# first items, i.e. the pilot callsets. Pilot callsets were inspected in development, so they
# are not eligible to be held out as unseen.
ML_SEED, ML_HELD_OUT_K = 20261223, 12
COLUMNS = ("submission_id", "sample", "url", "size", "sha256")


def snapshot_from_record(record_path: Path, out: Path = SNAPSHOT, pattern: re.Pattern = FILE_RE) -> int:
    record = json.loads(record_path.read_text())
    comps = record["ResultData"][0]["components"] if "ResultData" in record else record["components"]
    rows = []
    for comp in comps:
        m = pattern.match(comp.get("filepath", ""))
        if not m:
            continue
        cs = comp.get("checksum", {})
        if cs.get("algorithm", {}).get("tag") != "sha256":
            raise SystemExit(f"{comp['filepath']}: no sha256 in record")
        rows.append((m.group(1), m.group(2), comp["downloadURL"], str(comp["size"]), cs["hash"]))
    rows.sort()
    with out.open("w", newline="") as handle:
        w = csv.writer(handle, delimiter="\t", lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    return len(rows)


def read_snapshot(path: Path = SNAPSHOT) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


# Observed in genome-wide dry run 51154847093 (2026-12-22); GIAB publishes no checksums for these.
PARENT_PINS = {
    "HG003": {"vcf": ("a4f8fefa826f8d2c9457eacf6f4b2f6bfa29daef429d570ce04254c5e7b1121e", 147212428),
              "tbi": ("989305947e5af2e81ca8ad1087262a12cc87499b36163c49a7878dc9e18fcaa5", 1651307),
              "bed": ("652afd3046705af3200f9c87c255fef11bb212dd76c75a19999c9b2df8a3180c", 13219856)},
    "HG004": {"vcf": ("13c113d93eb2884ebb97573cbe558554d3fb0a8748a6d2263cf4616312ac14ff", 148948118),
              "tbi": ("05925a6b43cd6894b65a47a3b9612fee634d6a7164fdd02b5f4890f40e36cb9a", 1653057),
              "bed": ("88d1c926fdc8abd9c39b3e9fe2af3fc43dd67d284690a3dc6127b369d96bccad", 13081043)},
}


def parent_truth(sample: str) -> dict:
    base = f"{GIAB}/{PARENT_DIRS[sample]}/NISTv4.2.1/GRCh38/{sample}_GRCh38_1_22_v4.2.1_benchmark"
    urls = {"vcf": f"{base}.vcf.gz", "tbi": f"{base}.vcf.gz.tbi", "bed": f"{base}_noinconsistent.bed"}
    out = {}
    for part, url in urls.items():
        sha, size = PARENT_PINS[sample][part]
        out[part] = {"url": url, "md5": None, "sha256": sha, "bytes": size}
    out["pin_note"] = ("GIAB publishes no checksum file for v4.2.1 GRCh38; sha256 pinned from the files "
                       "observed in genome-wide dry run 51154847093 (2026-12-22).")
    return out


def follow_up_ml(hg002_ids: list[str], pilot_ids: list[str]) -> dict:
    import random

    pool = sorted(set(hg002_ids) - set(pilot_ids))
    held_out = sorted(random.Random(ML_SEED).sample(pool, ML_HELD_OUT_K))
    return {
        "status": "Q3/H4 moved out of S1 to a separate follow-up study (decided 2026-12-22, before freeze).",
        "split": ML_SPLIT,
        "held_out_submissions": {"sample": "HG002", "seed": ML_SEED, "k": ML_HELD_OUT_K,
                                 "pool_excludes_pilot": sorted(pilot_ids),
                                 "draw": "sorted(random.Random(seed).sample(sorted(pool), k))",
                                 "selected": held_out},
        "rules": [
            "S1 reports only aggregate tables for validation/test chromosomes and held-out submissions.",
            "S1 curation (Q4) samples flips from train chromosomes and non-held-out submissions only.",
            "No one inspects per-event rows of test chromosomes or held-out submissions before the "
            "follow-up protocol is frozen.",
        ],
    }


def build(rows: list[dict[str, str]], pilot: dict, results: list[dict[str, str]] | None = None) -> dict:
    if results is None:
        results = read_snapshot(RESULTS_SNAPSHOT)
    challenge = {(r["submission_id"], r["sample"]): {"url": r["url"], "size": int(r["size"]), "sha256": r["sha256"]}
                 for r in results}
    samples = {}
    for sample in SAMPLES:
        subs, excluded = [], []
        for r in (r for r in rows if r["sample"] == sample):
            sid = r["submission_id"]
            if sample == "HG002" and sid in HG002_EXCLUDED:
                excluded.append({"submission_id": sid, "reason": HG002_EXCLUDED[sid]})
                continue
            subs.append({"submission_id": sid, "url": r["url"], "size": int(r["size"]),
                         "sha256": r["sha256"], "sha256_sidecar_url": r["url"] + ".sha256"})
        missing = [s["submission_id"] for s in subs if (s["submission_id"], sample) not in challenge]
        if missing:
            raise SystemExit(f"{sample}: no challenge extended.csv for {missing}")
        if sample == "HG002":
            truths, comparison = pilot["truths"], pilot["comparison"]
        else:
            truths, comparison = {"v4.2.1": parent_truth(sample)}, None
        samples[sample] = {"truths": truths, "comparison": comparison,
                           "submissions": subs, "excluded": excluded,
                           "challenge_results": {s["submission_id"]: challenge[(s["submission_id"], sample)]
                                                 for s in subs}}
    return {
        "config_version": "0.1.0",
        "study": "S1 benchmark verdict stability",
        "stage": STAGE,
        "statement": "Genome-wide S1 config. chr20 is the development chromosome and is excluded from "
                     "every confirmatory output. No non-chr20 output may be produced before the "
                     "protocol freeze (protocol section 7).",
        "assembly": pilot["assembly"],
        "dev_contig": pilot["contig"],
        "contigs": CONTIGS,
        "reference": pilot["reference"],
        "contexts": pilot["contexts"],
        "engines": pilot["engines"],
        "source_record": {"url": "https://data.nist.gov/rmm/records/mds2-2336",
                          "snapshot": "data/s1/source/nist_submission_files.tsv",
                          "challenge_results_snapshot": "data/s1/source/nist_challenge_results_files.tsv",
                          "retrieved": "2026-12-22"},
        "dry_run": {"contigs": [pilot["contig"]],
                    # 0GOOR uses bare chromosome names: exercises deviation D2 on chr20.
                    "jobs": [{"sample": s, "submission_id": "K33QJ"} for s in SAMPLES]
                    + [{"sample": "HG002", "submission_id": "0GOOR"}]},
        "samples": samples,
        "follow_up_ml": follow_up_ml([s["submission_id"] for s in samples["HG002"]["submissions"]],
                                     pilot["selection"]["selected"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", type=Path, help="saved NIST record JSON; refreshes the snapshot TSV")
    args = parser.parse_args(argv)
    if args.record:
        print(f"snapshot rows: {snapshot_from_record(args.record)}")
        print(f"results rows: {snapshot_from_record(args.record, RESULTS_SNAPSHOT, RESULTS_RE)}")
    pilot = json.loads(PILOT.read_text())
    cfg = build(read_snapshot(), pilot)
    OUT.write_text(json.dumps(cfg, indent=2) + "\n")
    print({s: len(v["submissions"]) for s, v in cfg["samples"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
