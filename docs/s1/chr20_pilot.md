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
