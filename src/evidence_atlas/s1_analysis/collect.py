"""Load and validate the genome-wide job records before any analysis.

Every job writes ``job_summary.json``. This module checks that the set of
records is exactly one confirmatory run of the frozen config:

- every record is ``mode == "confirmatory"``, from one run id and one commit,
  and carries the sha256 of the config the analysis is given;
- no record compared chr20 (development only, protocol section 7) or any
  chromosome outside the config;
- every planned (sample, submission) job is present at most once.

Failed, missing and fully excluded jobs are not errors here: they are
listed with their reasons (protocol section 4, eligibility) and the
section 10 stop rule (> 10% mechanical failure) is evaluated.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from evidence_atlas.s1.genome import plan_jobs
from evidence_atlas.s1_analysis.constants import MAX_MECHANICAL_FAILURE_FRACTION

STATUS_PASS = "S1_JOB_PASS"
STATUS_EXCLUDED = "S1_JOB_EXCLUDED_ALL_CONTIGS"


class CollectError(ValueError):
    """The records are not one clean confirmatory run; nothing is computed."""


@dataclass
class JobRecord:
    sample: str
    submission_id: str
    status: str
    summary: dict
    path: Path

    @property
    def passed(self) -> bool:
        return self.status == STATUS_PASS


@dataclass
class Collection:
    run_id: str
    git_sha: str
    config_sha256: str
    jobs: dict[tuple[str, str], JobRecord] = field(default_factory=dict)
    missing: list[tuple[str, str]] = field(default_factory=list)

    def passed(self, sample: str) -> list[JobRecord]:
        return sorted((j for (s, _), j in self.jobs.items() if s == sample and j.passed),
                      key=lambda j: j.submission_id)

    def manifest(self) -> dict:
        planned = len(self.jobs) + len(self.missing)
        failed = [(j.sample, j.submission_id, j.status) for j in self.jobs.values()
                  if j.status not in (STATUS_PASS, STATUS_EXCLUDED)]
        excluded_all = [(j.sample, j.submission_id) for j in self.jobs.values()
                        if j.status == STATUS_EXCLUDED]
        contig_exclusions = []
        for j in sorted(self.jobs.values(), key=lambda j: (j.sample, j.submission_id)):
            per_contig = j.summary.get("per_contig") or {}
            for contig, reason in sorted((j.summary.get("contigs_excluded") or {}).items()):
                row = {"sample": j.sample, "submission_id": j.submission_id, "contig": contig,
                       "reason": reason}
                detail = per_contig.get(contig) or {}
                for k in ("engine", "truth", "error"):  # deviation D9 engine-error exclusions
                    if k in detail:
                        row[k] = detail[k]
                contig_exclusions.append(row)
        mechanical = len(failed) + len(self.missing)
        fraction = mechanical / planned if planned else 0.0
        return {
            "run_id": self.run_id, "git_sha": self.git_sha, "config_sha256": self.config_sha256,
            "planned_jobs": planned, "records": len(self.jobs),
            "passed": sum(j.passed for j in self.jobs.values()),
            "failed": [{"sample": s, "submission_id": i, "status": st} for s, i, st in sorted(failed)],
            "missing": [{"sample": s, "submission_id": i} for s, i in sorted(self.missing)],
            "excluded_all_contigs": [{"sample": s, "submission_id": i} for s, i in sorted(excluded_all)],
            "contig_exclusions": contig_exclusions,
            "non_acgt_ref_removed": _ref_removed_totals(self.jobs.values(), "non_acgt_ref_removed"),
            "alt_equals_ref_removed": _ref_removed_totals(self.jobs.values(), "alt_equals_ref_removed"),
            "mechanical_failure_fraction": fraction,
            "stop_rule_triggered": fraction > MAX_MECHANICAL_FAILURE_FRACTION,
        }


def _ref_removed_totals(jobs, field: str) -> dict[str, dict[str, int]]:
    """Deviation D6 / D9 removal counts, summed per sample and input (always reported)."""
    out: dict[str, dict[str, int]] = {}
    for j in jobs:
        for c in (j.summary.get("per_contig") or {}).values():
            for k, n in (c.get(field) or {}).items():
                bucket = out.setdefault(j.sample, {})
                bucket[k] = bucket.get(k, 0) + int(n)
    return out


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def collect(summary_paths: list[Path], cfg: dict, config_sha256: str) -> Collection:
    """Validate ``job_summary.json`` files against the frozen config."""
    allowed_contigs = set(cfg["contigs"])
    dev = cfg["dev_contig"]
    planned = {(j["sample"], j["submission_id"]) for j in plan_jobs(cfg, "confirmatory")}
    records: dict[tuple[str, str], JobRecord] = {}
    run_ids, shas, cfg_shas = set(), set(), set()
    for p in sorted(summary_paths):
        s = json.loads(Path(p).read_text())
        where = f"{p}"
        if s.get("mode") != "confirmatory":
            raise CollectError(f"{where}: mode is {s.get('mode')!r}, not confirmatory")
        run_ids.add(str(s.get("run_id")))
        shas.add(str(s.get("git_sha")))
        cfg_shas.add(str(s.get("config_sha256")))
        key = (s["sample"], s["submission_id"])
        if key not in planned:
            raise CollectError(f"{where}: {key} is not a planned confirmatory job")
        if key in records:
            raise CollectError(f"{where}: duplicate record for {key}")
        contigs = set((s.get("per_contig") or {}).keys()) | set(s.get("contigs_compared") or [])
        if dev in contigs:
            raise CollectError(f"{where}: contains {dev}, which is development-only")
        extra = contigs - allowed_contigs
        if extra:
            raise CollectError(f"{where}: chromosomes outside the config: {sorted(extra)}")
        records[key] = JobRecord(s["sample"], s["submission_id"], str(s.get("status")), s, Path(p))
    if not records:
        raise CollectError("no job records found")
    if len(run_ids) != 1:
        raise CollectError(f"records come from more than one run: {sorted(run_ids)}")
    if len(shas) != 1:
        raise CollectError(f"records come from more than one commit: {sorted(shas)}")
    if cfg_shas != {config_sha256}:
        raise CollectError(f"config sha256 mismatch: records {sorted(cfg_shas)}, given {config_sha256}")
    return Collection(run_id=run_ids.pop(), git_sha=shas.pop(), config_sha256=config_sha256,
                      jobs=records, missing=sorted(planned - set(records)))
