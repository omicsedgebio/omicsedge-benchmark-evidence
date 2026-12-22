# S1 genome-wide run

Workflow: `.github/workflows/s1_genome.yml` (manual only). Runner: `scripts/s1/run_s1_job.py`.
Config: `config/s1/genome.json`, built by `scripts/s1/build_genome_config.py` from
`data/s1/source/nist_submission_files.tsv` (192 submission VCFs; ID, sample, URL, size and sha256
from the NIST mds2-2336 record, retrieved 2026-12-22).

## Jobs

- **One job per (sample, submission).** HG002 has 62 callsets (ES3XW/J04SL excluded), HG003 has 64 and HG004 has 64: 190 jobs in one matrix, at most 20 at a time.
- **One chromosome at a time inside a job.** The intermediate files are deleted after each chromosome. This bounds memory and disk on a standard runner.
- **Summaries merge by adding counts.** Rates are recomputed from the summed counts, never averaged (`evidence_atlas.s1.merge`). A test checks that merging per-chromosome summaries gives exactly the summary of all rows compared together.

## Comparisons per job

| Name | What | Samples |
|---|---|---|
| `truth:happy` | hap.py, v4.2.1 vs v5.0q, record-level (Q1, primary) | HG002 |
| `truth:happy_allele_level` | same, allele-level unit (H3 pair) | HG002 |
| `truth:aardvark` | aardvark, v4.2.1 vs v5.0q (cross-engine check) | HG002 |
| `engine:<truth>` | hap.py vs aardvark on the same truth (Q2) | all |

## Outputs per job

- `job_summary.json`:
  - inputs with observed digests;
  - runtime and tool versions;
  - per-chromosome and merged summaries, including contexts and attribution.
- `q1_events.tsv.gz`: every Q1 event row (HG002).
- `engine_events.tsv.gz`: every hap.py-vs-aardvark event row, with a `comparison` column. It is kept for the follow-up ML study (protocol §16).
- `flips.tsv.gz`: flip rows of every comparison, with a `comparison` column.

## Follow-up ML split (fixed before freeze)

`config/s1/genome.json` → `follow_up_ml`:
- **Chromosomes:** train chr1–10, validation chr11–16, test chr17, 18, 19, 21, 22.
- **Held-out callsets:** 12 non-pilot HG002 callsets (seed 20261223).
- **Checks:** the code verifies that the split partitions the confirmatory chromosomes exactly and that the held-out draw reproduces.
- **What S1 may look at:** S1 shows only aggregate tables for validation/test chromosomes and held-out callsets, and draws its curation sample from train chromosomes only.

## Modes

- **`dry-run`:** chr20 only (the development chromosome), with 3 jobs: K33QJ for HG002, HG003 and HG004.
  - It checks the full matrix path.
  - It records the observed sha256 of the HG003/HG004 v4.2.1 truth files, which GIAB publishes no checksums for. Those values are then pinned in the config before freeze.
  - Its output is development-only.
- **`confirmatory`:** chr1–22 without chr20, all 190 jobs. The code refuses it unless all three hold:
  - `config/s1/genome.json` has `stage: frozen`;
  - every input is pinned;
  - `docs/s1/s1_protocol.lock` verifies (`scripts/s1/freeze_s1_protocol.py --check`).

  This enforces protocol section 7: no non-chr20 output before the freeze.

## Freeze

`scripts/s1/freeze_s1_protocol.py --write` is the freeze and needs the owner's approval. It hashes:
- the S1 docs, configs and source snapshots;
- the S1 code and workflows;
- the comparator lock.

After `--write`, the lock is committed and tagged `s1-protocol-v1.0`.

## Dry run (run 51154847093, 2026-12-22, chr20 only, development)

- **Status:** all 3 jobs passed (K33QJ for HG002, HG003 and HG004).
- **Wall time:** HG002 151 s, HG003 65 s, HG004 74 s, setup included.
- **Matches the pilot:** HG002 K33QJ reproduces the chr20 pilot (runs 51144917463 / 51150869808) exactly:

  | Comparison | Flips / events |
  |---|---|
  | `truth:happy` | 11 / 81,959 |
  | `truth:aardvark` | 13 / 82,204 |
  | `engine:v4.2.1` | 61 / 82,509 |
  | `engine:v5.0q` | 284 / 93,209 |

  The genome-wide runner therefore gives the same results as the pilot code.
- **Pins:** the HG003/HG004 v4.2.1 truth files observed in this run are now pinned by sha256 in `build_genome_config.py`. GIAB publishes no checksums for them.
- **Challenge results:** the Truth Challenge V2 `extended.csv` results for every job submission and sample (192 files, NIST sha256) are pinned for the §8.1 reproduction gate (`data/s1/source/nist_challenge_results_files.tsv`).
- **Pin status:** every input to the confirmatory run is now pinned. `unpinned_inputs()` is empty.

## Second dry run (run 51157751877, after keeping full engine rows)

- **Status:** all 3 jobs passed.
- **Numbers unchanged:** identical to run 51154847093 for HG002 K33QJ.
- **Output size on chr20:** `engine_events.tsv.gz` was 4.3 MB for HG002 and 1.9 MB each for HG003 and HG004. In total, HG002's chr20 output was 6.6 MB.
- **Genome-wide estimate** (scaling chr20 by about 45×):
  - about 300 MB per HG002 job and 85 MB per HG003/HG004 job;
  - about 30 GB in total;
  - well inside the 1.5 GB per-job cap and the 2 GiB per-release-asset limit.
