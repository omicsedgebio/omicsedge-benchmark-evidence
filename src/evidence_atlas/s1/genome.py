"""Genome-wide S1 job planning and config rules (offline, testable).

Two modes:

- ``dry-run``: the development chromosome only (chr20), a few fixed jobs.
  Truth files may still be unpinned; their observed sha256 is recorded so
  they can be pinned before the freeze. Output is development-only.
- ``confirmatory``: chr1-22 without chr20, every eligible submission. Allowed
  only once the config is frozen (``stage == "frozen"``) and every input is
  pinned. This is the rule that keeps non-chr20 output from existing before
  the protocol freeze (protocol section 7).
"""

from __future__ import annotations

from typing import Any

MODES = ("dry-run", "confirmatory")
EXPECTED_POOLS = {"HG002": 62, "HG003": 64, "HG004": 64}


class GenomeConfigError(ValueError):
    """The genome-wide config breaks a study rule."""


def _pinned(spec: dict[str, Any]) -> bool:
    sha, md5 = spec.get("sha256"), spec.get("md5")
    return (isinstance(sha, str) and len(sha) == 64) or (isinstance(md5, str) and len(md5) == 32)


def unpinned_inputs(cfg: dict[str, Any]) -> list[str]:
    out = []
    for name in ("fasta", "fai", "gzi"):
        if not _pinned(cfg["reference"][name]):
            out.append(f"reference.{name}")
    for sample, s in cfg["samples"].items():
        for label, truth in s["truths"].items():
            for part in ("vcf", "tbi", "bed"):
                if not _pinned(truth[part]):
                    out.append(f"{sample}.truths.{label}.{part}")
        for sub in s["submissions"]:
            if not _pinned(sub):
                out.append(f"{sample}.{sub['submission_id']}")
    for bed in cfg["contexts"]["beds"]:
        if not _pinned(bed):
            out.append(f"contexts.{bed['context_id']}")
    if not _pinned(cfg["engines"]["aardvark"]):
        out.append("engines.aardvark")
    return out


def validate_genome_config(cfg: dict[str, Any], mode: str) -> None:
    if mode not in MODES:
        raise GenomeConfigError(f"mode must be one of {MODES}")
    dev = cfg["dev_contig"]
    if dev in cfg["contigs"]:
        raise GenomeConfigError(f"{dev} is the development chromosome and must not be a confirmatory contig")
    if cfg["dry_run"]["contigs"] != [dev]:
        raise GenomeConfigError("the dry run may use the development chromosome only")
    for sample, n in EXPECTED_POOLS.items():
        got = len(cfg["samples"][sample]["submissions"])
        if got != n:
            raise GenomeConfigError(f"{sample}: {got} submissions, expected {n}")
    hg002 = {s["submission_id"] for s in cfg["samples"]["HG002"]["submissions"]}
    if hg002 & {"ES3XW", "J04SL"}:
        raise GenomeConfigError("ES3XW/J04SL must be excluded from HG002")
    for sample, s in cfg["samples"].items():
        comp = s["comparison"]
        if comp is not None and set(comp["order"]) != set(s["truths"]):
            raise GenomeConfigError(f"{sample}: comparison truths differ from the configured truths")
    ml = cfg.get("follow_up_ml")
    if ml is None:
        raise GenomeConfigError("follow_up_ml split must be fixed before any confirmatory output")
    parts = [set(ml["split"][k]) for k in ("train", "validation", "test")]
    if set().union(*parts) != set(cfg["contigs"]) or sum(map(len, parts)) != len(cfg["contigs"]):
        raise GenomeConfigError("follow_up_ml split must partition the confirmatory contigs exactly")
    held = ml["held_out_submissions"]
    pool = sorted({s["submission_id"] for s in cfg["samples"][held["sample"]]["submissions"]}
                  - set(held["pool_excludes_pilot"]))
    import random

    if sorted(random.Random(held["seed"]).sample(pool, held["k"])) != held["selected"]:
        raise GenomeConfigError("follow_up_ml held-out submissions do not match the seeded draw")
    if mode == "confirmatory":
        if cfg.get("stage") != "frozen":
            raise GenomeConfigError("confirmatory runs need a frozen config (stage == 'frozen')")
        missing = unpinned_inputs(cfg)
        if missing:
            raise GenomeConfigError("confirmatory runs need every input pinned; unpinned: " + ", ".join(missing))


def plan_jobs(cfg: dict[str, Any], mode: str) -> list[dict[str, str]]:
    """The job matrix: one job per (sample, submission)."""
    validate_genome_config(cfg, mode)
    if mode == "dry-run":
        jobs = [dict(j) for j in cfg["dry_run"]["jobs"]]
    else:
        jobs = [{"sample": sample, "submission_id": sub["submission_id"]}
                for sample, s in sorted(cfg["samples"].items()) for sub in s["submissions"]]
    known = {(sample, sub["submission_id"]) for sample, s in cfg["samples"].items() for sub in s["submissions"]}
    for j in jobs:
        if (j["sample"], j["submission_id"]) not in known:
            raise GenomeConfigError(f"unknown job {j}")
    if len(jobs) > 256:
        raise GenomeConfigError("GitHub Actions allows at most 256 jobs per matrix")
    return jobs


def job_contigs(cfg: dict[str, Any], mode: str) -> list[str]:
    return list(cfg["dry_run"]["contigs"]) if mode == "dry-run" else list(cfg["contigs"])
