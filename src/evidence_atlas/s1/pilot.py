"""Pure, offline-testable pieces of the S1 chr20 development pilot.

The pilot runner (``scripts/s1/run_chr20_pilot.py``) downloads public files
and runs hap.py, which only happens on a GitHub-hosted runner. Everything
that decides *what* is run and *whether an input is acceptable* lives here,
so it can be unit-tested without network access or genomic data:

- the submission pool is deduplicated by content hash, and the seeded draw is
  recomputed and must equal the selection recorded in the config (so nobody
  can quietly swap a submission after seeing results);
- checksums are compared against the pins in the config;
- a query VCF header must declare the expected contig with the expected
  length, otherwise the submission is excluded with a reason (never dropped
  silently, never because of its performance).
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PILOT_CONFIG_VERSION = "0.1.0"


class PilotConfigError(ValueError):
    """The pilot configuration is inconsistent and must not be run."""


def file_digest(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def dedupe_pool(submissions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Keep the first submission ID (sorted) per sha256; report the dropped ones."""
    kept: dict[str, dict[str, Any]] = {}
    dropped: list[dict[str, str]] = []
    for sub in sorted(submissions, key=lambda s: s["submission_id"]):
        first = kept.get(sub["sha256"])
        if first is None:
            kept[sub["sha256"]] = sub
        else:
            dropped.append({"kept": first["submission_id"], "dropped": sub["submission_id"], "sha256": sub["sha256"]})
    return sorted(kept.values(), key=lambda s: s["submission_id"]), dropped


def draw(pool_ids: list[str], seed: int, k: int) -> list[str]:
    return random.Random(seed).sample(sorted(pool_ids), k)


def load_config(path: Path) -> dict[str, Any]:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_config(cfg)
    return cfg


def validate_config(cfg: dict[str, Any]) -> None:
    problems: list[str] = []
    if cfg.get("config_version") != PILOT_CONFIG_VERSION:
        problems.append(f"config_version {cfg.get('config_version')!r} != {PILOT_CONFIG_VERSION}")
    if cfg.get("stage") != "DEVELOPMENT_PILOT":
        problems.append("stage must be DEVELOPMENT_PILOT")
    if cfg.get("contig") != "chr20":
        problems.append("the development pilot is chr20 only (protocol section 7)")
    comparison = cfg.get("comparison", {})
    truths = cfg.get("truths", {})
    for side in ("a", "b"):
        if comparison.get(side) not in truths:
            problems.append(f"comparison.{side} is not a configured truth")
    subs = cfg.get("submissions", [])
    ids = [s["submission_id"] for s in subs]
    if len(ids) != len(set(ids)):
        problems.append("duplicate submission IDs in the pool")
    for s in subs:
        if len(str(s.get("sha256", ""))) != 64:
            problems.append(f"{s.get('submission_id')}: sha256 missing or malformed")
    beds = cfg.get("contexts", {}).get("beds", [])
    ids = [b.get("context_id") for b in beds]
    if "NON_DIFFICULT" not in ids or len(ids) != len(set(ids)):
        problems.append("contexts must list unique context IDs including NON_DIFFICULT")
    for b in beds:
        if len(str(b.get("md5", ""))) != 32:
            problems.append(f"context {b.get('context_id')}: md5 missing or malformed")
    av = cfg.get("engines", {}).get("aardvark", {})
    if len(str(av.get("sha256", ""))) != 64 or not str(av.get("url", "")).startswith("https://github.com/PacificBiosciences/aardvark/"):
        problems.append("engines.aardvark must be pinned to a PacificBiosciences release by sha256")
    sel = cfg.get("selection", {})
    if sel.get("performance_consulted") is not False:
        problems.append("selection.performance_consulted must be false")
    if not problems:
        pool, dropped = dedupe_pool(subs)
        recorded_dups = {(d["kept"], d["dropped"]) for d in sel.get("duplicates", [])}
        if {(d["kept"], d["dropped"]) for d in dropped} != recorded_dups:
            problems.append("recorded duplicates do not match the pool")
        expected = draw([s["submission_id"] for s in pool], sel["seed"], sel["k"])
        if sel.get("selected") != expected:
            problems.append(f"selection {sel.get('selected')} != seeded draw {expected}")
    if problems:
        raise PilotConfigError("; ".join(problems))


def selected_submissions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = {s["submission_id"]: s for s in cfg["submissions"]}
    return [by_id[i] for i in cfg["selection"]["selected"]]


def check_digest(path: Path, *, md5: str | None = None, sha256: str | None = None) -> dict[str, str]:
    """Return observed digests; raise if a pinned digest does not match."""
    observed = {"sha256": file_digest(path, "sha256")}
    if sha256 and observed["sha256"] != sha256:
        raise PilotConfigError(f"{Path(path).name}: sha256 {observed['sha256']} != pinned {sha256}")
    if md5:
        observed["md5"] = file_digest(path, "md5")
        if observed["md5"] != md5:
            raise PilotConfigError(f"{Path(path).name}: md5 {observed['md5']} != pinned {md5}")
    return observed


def parse_sidecar(text: str) -> str:
    """NIST .sha256 sidecars hold the bare hex digest (optionally followed by a name)."""
    token = text.strip().split()[0] if text.strip() else ""
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token.lower()):
        raise PilotConfigError("sha256 sidecar is not a 64-character hex digest")
    return token.lower()


@dataclass(frozen=True)
class HeaderCheck:
    eligible: bool
    reason: str
    contigs: int


def check_vcf_header(header_text: str, contig: str, length: int) -> HeaderCheck:
    """Mechanical eligibility: the header must declare `contig` with `length`."""
    contigs: dict[str, int | None] = {}
    saw_chrom_line = False
    for line in header_text.splitlines():
        if line.startswith("##contig=<"):
            fields = dict(
                part.split("=", 1) for part in line[len("##contig=<"):].rstrip(">").split(",") if "=" in part
            )
            if "ID" in fields:
                contigs[fields["ID"]] = int(fields["length"]) if fields.get("length", "").isdigit() else None
        elif line.startswith("#CHROM"):
            saw_chrom_line = True
    if not saw_chrom_line:
        return HeaderCheck(False, "EXCLUDED_UNREADABLE_HEADER", len(contigs))
    if contig not in contigs:
        bare = contig.removeprefix("chr")
        reason = "EXCLUDED_CONTIG_NAMING" if bare in contigs else "EXCLUDED_CONTIG_MISSING"
        return HeaderCheck(False, reason, len(contigs))
    if contigs[contig] is not None and contigs[contig] != length:
        return HeaderCheck(False, "EXCLUDED_CONTIG_LENGTH_MISMATCH", len(contigs))
    return HeaderCheck(True, "ELIGIBLE", len(contigs))
