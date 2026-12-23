# S1 confirmatory run log

This log records what happened during the confirmatory run. Only job statuses, job logs and exclusion reasons were read to write it. No flip rate or hypothesis quantity had been opened when it was written.

| Item | Value |
|---|---|
| Workflow | `s1_genome.yml`, mode `confirmatory` |
| Run | 51208237089 |
| Commit | `2928395` on main. Its locked files are identical to tag `s1-protocol-v1.0.3` (`8412bce`); the only difference is the unlocked `docs/s1/results/analysis_methods.md`. The plan job verified `S1_PROTOCOL_FROZEN`. |
| Started | 2026-12-23 00:27 UTC |
| Attempt 4 finished | 2026-12-23 09:36 UTC |
| Run finished (attempt 5) | 2026-12-23 17:22 UTC, conclusion `success` |
| Jobs | 191: the plan job plus 190 comparison jobs (HG002 62, HG003 64, HG004 64) |
| Result after attempt 4 | 189 comparison jobs succeeded, 1 failed (HG002 W91C1) |
| Final result | All 190 comparison jobs succeeded. The artifacts used are the newest for each of 190 names: 26.0 GB, each over 50 MB. The run also holds 22 older artifacts from cancelled or failed attempts, which are not used. |

## Attempts

All attempts ran on the same commit, in the same run, so they share the run id and config. The owner cancelled three attempts to free GitHub Actions runners for unrelated work. None of those cancels was caused by an S1 problem. Each re-run (`gh run rerun 51208237089 --failed`) repeated only the jobs that had not yet succeeded. Jobs that had succeeded were kept unchanged.

| Attempt | Window (UTC) | Outcome |
|---|---|---|
| 1 | 00:27 – 01:23 | Cancelled by the owner. The plan job and 4 HG002 comparison jobs (2OT9Q, 8H0ZB, 13678, 7NJ5C) had succeeded and were kept. |
| 2 | 03:00 – 03:25 | Cancelled by the owner. No comparison job finished. |
| 3 | 03:35 – 03:43 | Cancelled by the owner. No comparison job finished. |
| 4 | 03:49 – 09:36 | Completed. 185 comparison jobs succeeded and 1 failed (HG002 W91C1, see below). |
| 5 | 16:21 – 17:22 | Re-ran HG002 W91C1 only, under D8. It succeeded (`S1_JOB_PASS`), with all 21 chromosomes compared and no exclusions. |

Artifacts are selected by name, newest first, in both the archive workflow and the analysis workflow. A job that a cancel stopped part-way therefore never supplies the artifact used: the later successful attempt does.

Earlier confirmatory attempts were cancelled, and none of their outputs are used. The reasons are in protocol §13: D4, D7 and D10.

## Mechanical failure: HG002 W91C1 (handled under D8)

- **What happened.** The job failed after 77 seconds, before any comparison started. `docker pull` of the hap.py image, which is pinned by digest (`quay.io/biocontainers/hap.py@sha256:d63b963a…`), stopped early with `short read: expected 227912625 bytes but got 37748736: unexpected EOF`.
- **Cause.** A transient download failure from the container registry. It has nothing to do with the submission, the truth sets or the code.
- **Fix.** None needed in the code. The job is re-run on the same commit and in the same run (`gh run rerun 51208237089 --failed`, attempt 5), so it keeps the same run id, commit and config.
- **Why only this job is re-run (D8 condition).** The trigger, a failed image pull, is absent from every job that passed: a job cannot run a comparison without completing the pull. Docker checks the image against the pinned digest, so every job used identical engine bytes.
- **Stop rule (§10).** 1 of 190 jobs failed mechanically (0.5%), below the 10% limit. Owner cancels are not mechanical failures.

## Chromosome exclusions (handled under D9(c))

Six chromosome-level exclusions, all on chr6 and all from two submissions, in every sample:

| Sample | Submission | Contig | Engine (truth) | Error |
|---|---|---|---|---|
| HG002 | CZA1Y | chr6 | hap.py / vcfeval (v4.2.1) | `VCF record ALT allele with ID 1 is the same as REF` |
| HG002 | WX8VK | chr6 | hap.py / vcfeval (v4.2.1) | same |
| HG003 | CZA1Y | chr6 | hap.py / vcfeval (v4.2.1) | same |
| HG003 | WX8VK | chr6 | hap.py / vcfeval (v4.2.1) | same |
| HG004 | CZA1Y | chr6 | hap.py / vcfeval (v4.2.1) | same |
| HG004 | WX8VK | chr6 | hap.py / vcfeval (v4.2.1) | same |

The D9(a) input filter removes records whose ALT equals REF. The record vcfeval rejects in HG002 CZA1Y (`chr6 28719765 . C C 0 . . GT:AD:ADO:DP 1/1:.,.:0:0`) has QUAL 0, an empty INFO and an `ADO` FORMAT field. This suggests hap.py's own preprocessing created it, so it was not in the filtered input. An input filter cannot prevent this case. D9(c) covers it as written: the chromosome is excluded for that job, the exclusion and the engine error are recorded, and the job still passes on its other chromosomes.

The other 20 chromosomes of these six jobs were compared. In total, 6 of 189 × 21 job-chromosome pairs were excluded.
