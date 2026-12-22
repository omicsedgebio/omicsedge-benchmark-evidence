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
PILOT = ROOT / "config" / "s1" / "chr20_pilot.json"
OUT = ROOT / "config" / "s1" / "genome.json"
SAMPLES = ("HG002", "HG003", "HG004")
FILE_RE = re.compile(r"^submission_vcfs/(\w+)/\1_(HG00[234])\.vcf\.gz$")
GIAB = "https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/AshkenazimTrio"
PARENT_DIRS = {"HG003": "HG003_NA24149_father", "HG004": "HG004_NA24143_mother"}
HG002_EXCLUDED = {"ES3XW": "EXCLUDED_ARCHIVE_INTEGRITY", "J04SL": "EXCLUDED_ARCHIVE_INTEGRITY"}
CONTIGS = [f"chr{i}" for i in range(1, 23) if i != 20]
COLUMNS = ("submission_id", "sample", "url", "size", "sha256")


def snapshot_from_record(record_path: Path, out: Path = SNAPSHOT) -> int:
    record = json.loads(record_path.read_text())
    comps = record["ResultData"][0]["components"] if "ResultData" in record else record["components"]
    rows = []
    for comp in comps:
        m = FILE_RE.match(comp.get("filepath", ""))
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


def parent_truth(sample: str) -> dict:
    base = f"{GIAB}/{PARENT_DIRS[sample]}/NISTv4.2.1/GRCh38/{sample}_GRCh38_1_22_v4.2.1_benchmark"
    pending = {"md5": None, "sha256": None}
    return {
        "vcf": {"url": f"{base}.vcf.gz", **pending},
        "tbi": {"url": f"{base}.vcf.gz.tbi", **pending},
        "bed": {"url": f"{base}_noinconsistent.bed", **pending},
        "pin_note": "GIAB publishes no checksum file for v4.2.1 GRCh38; sha256 to be pinned from the "
                    "genome-wide dry run (chr20 only) before freeze.",
    }


def build(rows: list[dict[str, str]], pilot: dict) -> dict:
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
        if sample == "HG002":
            truths, comparison = pilot["truths"], pilot["comparison"]
        else:
            truths, comparison = {"v4.2.1": parent_truth(sample)}, None
        samples[sample] = {"truths": truths, "comparison": comparison,
                           "submissions": subs, "excluded": excluded}
    return {
        "config_version": "0.1.0",
        "study": "S1 benchmark verdict stability",
        "stage": "pre-freeze",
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
                          "retrieved": "2026-12-22"},
        "dry_run": {"contigs": [pilot["contig"]],
                    "jobs": [{"sample": s, "submission_id": "K33QJ"} for s in SAMPLES]},
        "samples": samples,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", type=Path, help="saved NIST record JSON; refreshes the snapshot TSV")
    args = parser.parse_args(argv)
    if args.record:
        print(f"snapshot rows: {snapshot_from_record(args.record)}")
    pilot = json.loads(PILOT.read_text())
    cfg = build(read_snapshot(), pilot)
    OUT.write_text(json.dumps(cfg, indent=2) + "\n")
    print({s: len(v["submissions"]) for s, v in cfg["samples"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
