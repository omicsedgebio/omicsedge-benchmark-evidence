#!/usr/bin/env python3
"""Header-only eligibility survey of every S1 query VCF (deviation D5).

For each (sample, submission) in ``config/s1/genome.json`` it streams the VCF
header only (the download stops at the first data line), applies the D2
contig renaming, and runs the frozen per-chromosome header check against the
GRCh38 lengths from the md5-pinned reference index. It reports, per file,
which confirmatory chromosomes would be compared or excluded, and why.

This reads eligibility metadata only, never variant records or results.
Runs only on a GitHub-hosted runner.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from header_provenance import read_header  # noqa: E402

from evidence_atlas.s1.contig_names import bare_to_chr_map  # noqa: E402
from evidence_atlas.s1.pilot import check_vcf_header  # noqa: E402


def renamed_header(lines: list[str], mapping: dict[str, str]) -> str:
    out = []
    for line in lines:
        if line.startswith("##contig=<"):
            for bare, chrom in mapping.items():
                if f"ID={bare}," in line or f"ID={bare}>" in line:
                    line = line.replace(f"ID={bare}", f"ID={chrom}", 1)
                    break
        out.append(line)
    return "\n".join(out) + "\n"


def survey_file(lines: list[str], contigs: list[str], lengths: dict[str, int]) -> dict:
    text = "\n".join(lines) + "\n"
    mapping = bare_to_chr_map(text, contigs)
    if mapping:
        text = renamed_header(lines, mapping)
    per = {c: check_vcf_header(text, c, lengths[c]).reason for c in contigs}
    return {"renamed": bool(mapping), "eligible": sum(r == "ELIGIBLE" for r in per.values()),
            "reasons": dict(sorted(Counter(per.values()).items())),
            "excluded": {c: r for c, r in per.items() if r != "ELIGIBLE"}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config/s1/genome.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        print("REFUSED: the header survey runs only on a GitHub-hosted runner.", file=sys.stderr)
        return 2
    cfg = json.loads(args.config.read_text())
    fai_spec = cfg["reference"]["fai"]
    fai = urllib.request.urlopen(fai_spec["url"], timeout=120).read()
    if hashlib.md5(fai).hexdigest() != fai_spec["md5"]:
        raise SystemExit("reference .fai md5 does not match its pin")
    lengths = {ln.split("\t")[0]: int(ln.split("\t")[1]) for ln in fai.decode().splitlines()}
    contigs = cfg["contigs"]
    files, totals = {}, Counter()
    for sample, s in sorted(cfg["samples"].items()):
        for sub in s["submissions"]:
            key = f"{sample}/{sub['submission_id']}"
            for attempt in range(3):
                try:
                    files[key] = survey_file(read_header(sub["url"]), contigs, lengths)
                    break
                except Exception as exc:  # recorded after the last attempt
                    files[key] = {"error": f"{type(exc).__name__}: {exc}"}
                    time.sleep(10)
            r = files[key]
            totals["error" if "error" in r else ("all_eligible" if r["eligible"] == len(contigs)
                                                 else ("none_eligible" if r["eligible"] == 0 else "partial"))] += 1
            totals["renamed"] += bool(r.get("renamed"))
    record = {"purpose": "Header-only eligibility survey (deviation D5); no variant records read.",
              "contigs": contigs, "totals": dict(sorted(totals.items())), "files": files}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(json.dumps(record["totals"]))
    for key, r in files.items():
        if "error" in r or r["eligible"] < len(contigs):
            print(key, r.get("error") or r["reasons"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
