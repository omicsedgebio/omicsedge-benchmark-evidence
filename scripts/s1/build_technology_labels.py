#!/usr/bin/env python3
"""Build per-submission technology labels for Truth Challenge V2 (S1).

Input: data/s1/source/submission_methods.txt (NIST mds2-2336, CC0; the same
content as the preprint's Supplemental Table 1), plus the submission IDs in
config/s1/chr20_pilot.json. Output: data/s1/technology_labels.tsv.

Rules (applied in order; never guessed):
1. SUBMISSION_NAME: technology words in the submission name
   (Illumina/Ilumina, PacBio/HiFi, ONT/Oxford Nanopore). Two or more
   technologies -> MULTI.
2. MAPPER_INFERRED: otherwise from mapper and parameters, only when
   unambiguous: pbmm2, map-pb or preset CCS -> PACBIO; map-ont -> ONT;
   only short-read mappers (BWA, Novoalign, GRAF, DRAGEN) -> ILLUMINA.
3. UNRESOLVED: no methods row, or an ambiguous mapper (e.g. winnowmap).
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
METHODS = ROOT / "data" / "s1" / "source" / "submission_methods.txt"
CONFIG = ROOT / "config" / "s1" / "chr20_pilot.json"
OUT = ROOT / "data" / "s1" / "technology_labels.tsv"

NAME_PATTERNS = {
    "ILLUMINA": re.compile(r"illumina|ilumina", re.I),
    "PACBIO": re.compile(r"pacbio|hifi", re.I),
    "ONT": re.compile(r"\bont\b|ont_|oxford n", re.I),
}
SHORT_READ = re.compile(r"\b(bwa|novoalign|graf|dragen)", re.I)
PACBIO_MAP = re.compile(r"pbmm2|map-pb|preset ccs", re.I)
ONT_MAP = re.compile(r"map-ont", re.I)
OTHER_LONG = re.compile(r"winnowmap|minimap2|minimpa2", re.I)


def label(name: str, mapper_text: str) -> tuple[str, str]:
    techs = sorted(t for t, rx in NAME_PATTERNS.items() if rx.search(name))
    if len(techs) >= 2:
        return "MULTI", "SUBMISSION_NAME:" + "+".join(techs)
    if len(techs) == 1:
        return techs[0], "SUBMISSION_NAME"
    pac, ont = bool(PACBIO_MAP.search(mapper_text)), bool(ONT_MAP.search(mapper_text))
    short = bool(SHORT_READ.search(mapper_text))
    long_other = bool(OTHER_LONG.search(mapper_text)) and not (pac or ont)
    if long_other:
        return "UNRESOLVED", "AMBIGUOUS_MAPPER"
    found = [t for t, hit in (("PACBIO", pac), ("ONT", ont), ("ILLUMINA", short)) if hit]
    if len(found) == 1:
        return found[0], "MAPPER_INFERRED"
    if len(found) >= 2:
        return "MULTI", "MAPPER_INFERRED:" + "+".join(sorted(found))
    return "UNRESOLVED", "NO_TECHNOLOGY_SIGNAL"


def build() -> list[dict[str, str]]:
    ids = [s["submission_id"] for s in json.loads(CONFIG.read_text())["submissions"]]
    text = METHODS.read_text(encoding="utf-8", errors="replace")
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    header = rows[1]
    methods = {}
    for r in rows[2:]:
        if len(r) > 2 and r[1] in ids:
            methods[r[1]] = r
    out = []
    for sid in sorted(ids):
        r = methods.get(sid)
        if r is None:
            out.append({"submission_id": sid, "team": "", "submission_name": "",
                        "technology": "UNRESOLVED", "basis": "NO_METHODS_ROW"})
            continue
        mapper_text = " ".join(r[3:6])
        tech, basis = label(r[2], mapper_text)
        out.append({"submission_id": sid, "team": r[0].strip(), "submission_name": r[2].strip(),
                    "technology": tech, "basis": basis})
    assert header[:3] == ["Team", "ID", "Submission_Name"], header[:3]
    return out


def main() -> int:
    rows = build()
    with OUT.open("w", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["technology"]] = counts.get(r["technology"], 0) + 1
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
