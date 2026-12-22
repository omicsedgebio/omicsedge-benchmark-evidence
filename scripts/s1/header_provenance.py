#!/usr/bin/env python3
"""Read only the VCF headers of selected NIST mds2-2336 submission files.

Used to resolve the ES3XW / J04SL HG002 duplicate: the two HG002 VCFs are
byte-identical in the NIST record, while their HG003/HG004 files differ.
Header provenance (caller command lines, model type, source lines) of each
sample's file is compared. Only the header is streamed; the download stops
at the first data line. Runs only on a GitHub-hosted runner.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

PROVENANCE = re.compile(r"^##(source|DeepVariant|commandline|command|.*[Cc]ommand.*|.*model.*|reference)", re.I)
MODEL = re.compile(r"model_type=([A-Za-z_]+)|--model[_-]type[= ]([A-Za-z_]+)", re.I)


def read_header(url: str, max_lines: int = 20000) -> list[str]:
    req = urllib.request.Request(url, headers={"User-Agent": "s1-header-check"})
    with urllib.request.urlopen(req, timeout=120) as resp, gzip.GzipFile(fileobj=resp) as gz:
        lines = []
        for raw in gz:
            line = raw.decode("utf-8", errors="replace").rstrip("\n")
            if not line.startswith("#"):
                break
            lines.append(line)
            if len(lines) >= max_lines:
                break
    return lines


def summarize(lines: list[str]) -> dict[str, object]:
    prov = [ln[:2000] for ln in lines if PROVENANCE.match(ln) and not ln.startswith("##contig")]
    models = sorted({(m.group(1) or m.group(2)).upper() for ln in lines for m in MODEL.finditer(ln)})
    chrom = next((ln for ln in lines if ln.startswith("#CHROM")), "")
    return {
        "header_lines": len(lines),
        "header_sha256": hashlib.sha256("\n".join(lines).encode()).hexdigest(),
        "contig_lines": sum(ln.startswith("##contig") for ln in lines),
        "sample_columns": chrom.split("\t")[9:],
        "model_types_found": models,
        "provenance_lines": prov,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config/s1/chr20_pilot.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        print("REFUSED: header checks run only on a GitHub-hosted runner.", file=sys.stderr)
        return 2
    spec = json.loads(args.config.read_text())["header_check"]
    results = {}
    for sid in spec["submission_ids"]:
        for sample in spec["samples"]:
            url = spec["url_template"].format(sid=sid, sample=sample)
            try:
                results[f"{sid}_{sample}"] = {"url": url, **summarize(read_header(url))}
            except Exception as exc:  # recorded, never hidden
                results[f"{sid}_{sample}"] = {"url": url, "error": f"{type(exc).__name__}: {exc}"}
    ids = spec["submission_ids"]
    same_hg002 = (results.get(f"{ids[0]}_HG002", {}).get("header_sha256")
                  == results.get(f"{ids[1]}_HG002", {}).get("header_sha256"))
    record = {"purpose": spec["purpose"], "hg002_headers_identical": same_hg002, "files": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    for key, r in results.items():
        print(key, r.get("model_types_found", r.get("error")), r.get("sample_columns", ""))
    print(f"HG002 headers identical: {same_hg002}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
