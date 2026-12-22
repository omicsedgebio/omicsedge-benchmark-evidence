#!/usr/bin/env python3
"""Compare two hap.py benchmark runs of the same callset, event by event.

Example (cloud runner only for real data; see docs/s1/verdict_flip.md):

    python scripts/s1/verdict_flip.py \
        --a HG002_v4.2.1.vcf.gz --a-label v4.2.1 --a-regions v4.2.1.bed \
        --b HG002_v5.0q.vcf.gz  --b-label v5.0q  --b-regions v5.0q.bed \
        --out-dir results/s1/dev/SUBMISSION

Writes events.tsv and summary.json and prints their SHA-256.
"""

from __future__ import annotations

import argparse
import json
import sys

from evidence_atlas.s1.verdict_flip import (
    VerdictFlipError,
    compare_runs,
    read_happy_vcf,
    read_regions,
    write_outputs,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for run in ("a", "b"):
        parser.add_argument(f"--{run}", required=True, help=f"hap.py annotated VCF for run {run.upper()}")
        parser.add_argument(f"--{run}-label", required=True, help=f"label for run {run.upper()}")
        parser.add_argument(f"--{run}-regions", required=True, help=f"benchmark-region BED for run {run.upper()}")
    parser.add_argument("--assembly", default="GRCh38")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    try:
        run_a = read_happy_vcf(args.a, args.a_label, args.assembly)
        run_b = read_happy_vcf(args.b, args.b_label, args.assembly)
        rows, summary = compare_runs(run_a, run_b, read_regions(args.a_regions), read_regions(args.b_regions))
    except VerdictFlipError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    digests = write_outputs(rows, summary, args.out_dir)
    print(json.dumps({"rows": len(rows), "outputs_sha256": digests,
                      "shared_region_flip_rate": summary["shared_region_flip_rate"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
