# S1 chr20 development pilot

Status: **DEVELOPMENT ONLY**. These results debug the pipeline and project compute. They are not confirmatory and not Evidence Atlas evidence (protocol draft v0.1, section 7).

## What it runs

`.github/workflows/s1_chr20_pilot.yml` is manual-only (`workflow_dispatch`) and runs on a GitHub-hosted runner. `scripts/s1/run_chr20_pilot.py` refuses to run anywhere else. For each selected HG002 submission from the precisionFDA Truth Challenge V2 (NIST mds2-2336, CC0) it:

1. downloads the VCF and checks its sha256 against the NIST metadata record and against NIST's `.sha256` sidecar;
2. checks that the header declares `chr20` with the GRCh38 length. If it doesn't, the submission is recorded as `EXCLUDED_*` with a reason, never dropped silently;
3. runs hap.py 0.3.15 with RTG vcfeval 3.12.1, using the digest-pinned Atlas v1 comparator lock (`environment/comparator-lock.yaml`), on chr20 against GIAB HG002 v4.2.1 and v5.0q, each with its own benchmark BED;
4. compares the two annotated VCFs event by event (`evidence_atlas.s1.verdict_flip`);
5. reports shared-region flip rates for the five Atlas v1 contexts and the H1 DIFFICULT / NON_DIFFICULT split (`evidence_atlas.s1.contexts`).

## Inputs (pinned in `config/s1/chr20_pilot.json`)

| Input | Pin |
|---|---|
| GRCh38 no-alt analysis set (FASTA, FAI, GZI) | md5, the same pins as Atlas v1 Phase 2C |
| GIAB v5.0q GRCh38 smvar VCF, TBI, BED | md5 from GIAB `checksum.md5` |
| GIAB v4.2.1 GRCh38 VCF, TBI, BED | none published; the observed sha256 is recorded and pinned before freeze |
| 64 HG002 submission VCFs | sha256 from the NIST record, rechecked against the sidecar at run time |

## Selection

The pool is the 64 HG002 VCFs in the NIST record, deduplicated by sha256. J04SL is byte-identical to ES3XW (same size and sha256 in the record), so 63 unique callsets remain. Four are drawn with `random.Random(20261222).sample(sorted IDs, 4)`: K33QJ, Y8QR8, 8H0ZB, 32LOW. Performance was not consulted. `evidence_atlas.s1.pilot.validate_config` recomputes the draw and rejects any edited selection.

## Outputs

The workflow artifact `results/s1/chr20_pilot/` contains:

- `pilot_summary.json`: inputs with hashes, runtime versions, per-submission status, hap.py wall times, and the GitHub run identity;
- per submission: `summary.json`, `events.tsv.gz`, `happy_summary.<truth>.csv`;
- logs.

The artifact is size-capped and expires after 14 days.

## Known caveats

- **HG002 was the challenge's training sample.** Participants had the HG002 v4.x benchmark, while HG003 and HG004 were blinded. Some HG002 submissions may be tuned toward v4.x, which could bias v4.2.1-vs-v5.0q flips. To be verified against the challenge paper and handled as a pre-registered limitation and sensitivity analysis before freeze.
- **v5.0q is a draft.** GIAB describes it as a draft, assembly-based benchmark under active development.

## Engine comparison (Q2/H3): hap.py vs aardvark

Added on branch `s1/aardvark` (2026-12-22). Development only, chr20.

- **Engine:** aardvark v1.3.0 (PacificBiosciences, MIT). The Linux x86_64 release binary is pinned by its sha256 (`12943b0d…c2c6c2`, from the GitHub release asset digest) in `config/s1/chr20_pilot.json`. The config check rejects an unpinned engine.
- **Run:** `aardvark compare --preset small --threads 2` for each truth version. It uses the same chr20 reference, sliced truth VCF, truth BED and query as hap.py.
- **Unit of comparison:** aardvark splits multi-allelic sites and scores each ALT allele separately, while hap.py gives one verdict per record. Q2 therefore uses an allele-level identity rule, `s1-allele-level/0.1.0` (`src/evidence_atlas/s1/engines.py`):
  - each hap.py het-alt record is split into its two alleles, and both inherit its verdict;
  - flips on these split keys are reported separately (`flips_on_expanded_het_alt`), because they can come from the different scoring unit rather than a real engine disagreement.
- **Q1 is unaffected:** the truth-version comparison keeps `s1-gt-allele-exact/0.2.0`.
- **Region handling:** aardvark excludes variants that are not fully contained in the BED. Partly-contained events therefore show up as `EVENT_ONLY_IN_RUN` on the hap.py side, not as flips. `link_counts` in `pilot_summary.json` makes this visible.
- **Also reported:** aardvark's own v4.2.1 → v5.0q flip rate and attribution, as a cross-engine check on the Q1 result.
- **Failure handling:** an aardvark failure is recorded per submission as `engines.status` and does not fail the hap.py result.

## Header provenance check (ES3XW / J04SL)

`scripts/s1/header_provenance.py` streams only the VCF headers of ES3XW and J04SL for HG002/HG003/HG004 from the NIST record. Download stops at the first data line. It records:
- the header sha256;
- sample columns;
- caller/model provenance lines.

The aim is to decide which submission the byte-identical HG002 file belongs to. Until that is resolved, both stay excluded from the HG002 pool. The step runs on the hosted runner only, is non-blocking, and writes `header_provenance.json` into the pilot artifact.
