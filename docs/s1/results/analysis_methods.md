# S1 confirmatory analysis: implementation notes

Written 2026-12-22, after the protocol freeze (v1.0, lock revision v1.0.2) and **before any confirmatory result was seen**.

The analysis code lives outside the S1 lock:
- `src/evidence_atlas/s1_analysis/`;
- `scripts/s1_analysis/run_analysis.py`;
- `.github/workflows/analysis_s1_confirmatory.yml` and `archive_s1_confirmatory.yml`.

The protocol allows such post-freeze code only to implement the frozen definitions. It may not change a unit, a denominator, a threshold, a seed or a sample. This note covers two things:
- the choices the protocol leaves to the implementation;
- the protocol section each step implements.

A test (`tests/s1_analysis/test_protocol_and_cli.py`) checks that every threshold, seed and sample size used by the code still appears in the protocol text.

## Order of steps (enforced by code)

1. **Record check.**
   - Every `job_summary.json` must come from one confirmatory run, one commit and the frozen config (same sha256).
   - No record may contain chr20 (development only, §7) or a chromosome outside the config.
   - Failed, missing and fully excluded jobs are listed with their reasons.
   - The §10 stop rule is checked: more than 10% of the 190 jobs failed or missing stops the analysis.
2. **Reproduction gate (§8.1).** If it fails, the hypotheses and the curation draw are refused. The only exception is a §13 deviation id that mentions the gate.
3. **Hypotheses (§3) and descriptive tables (§8.2, §8.3).**
4. **Q4 curation sheets (§8.4).**
5. **H5 scoring (§8.4).** This runs only after the curator has labelled every case.

## Choices left to the implementation

| Topic | Choice | Why |
|---|---|---|
| Wilcoxon signed-rank (H3) | Exact null distribution over all sign assignments (dynamic programming); zero differences dropped; midranks for ties. Two-sided p = 2 × the smaller one-sided p, capped at 1. | Exact at n ≈ 62 and valid with ties; no library default involved. |
| Bootstrap | Percentile method; one `random.Random(20261222)` stream; each replicate draws n callsets with `randrange`. Quantiles use linear interpolation between order statistics (numpy's default). | Stated so anyone can reproduce the interval exactly. |
| Undefined bootstrap replicates | A replicate whose statistic is undefined (zero denominator) is kept as +inf and counted. | Can only widen the upper side; the count is reported. |
| H1, no NON_DIFFICULT flips | Ratio is +inf, written as `"inf"` in JSON. | A ratio with zero flips in the denominator class is unbounded, not missing. |
| Callsets without a rate | A callset with zero core linked events in a unit has no rate there; it is left out of that median and counted. | No imputation. |
| H3 sensitivity without split het-alt keys | Flips on split keys are removed from both numerators; denominators are unchanged. | The job records count those flips but not the matching denominator events. This is stated with the result and is not confirmatory. |
| Variant type of a het-alt pair key | `complex`, following §6.7 literally (the ALT field holds two alleles). How many complex events are het-alt pairs is reported separately. | Keeps the frozen rule while making its effect visible. |
| Indels of 50 bp or more | Reported in their own `50+` bin. | §6.7 defines bins only up to 49 bp. |
| Gate row selection | `extended.csv` rows with Type SNP/INDEL, Filter PASS, Subtype `*`, Subset `*` and Genotype `*`. Exactly one row per type is required. | Matches §8.1; refuses ambiguous input. |
| Curation pool order | The pool is sorted by (submission, chromosome number, start, key) before drawing. | The draw cannot depend on download order. |
| Curation seed use | `random.Random(20261224)`: first `sample(pool, 200)`, then one `random()` per case in id order to decide whether the v4.2.1 verdict is shown as X. | §8.4 fixes the seed but not how X/Y order is drawn; it is fixed here, before the draw. |
| Re-review | `random.Random(20261225)`: `sample` of 40 case ids, then shuffle the presentation order, then re-draw X/Y for each case. New ids R01–R40. | A blind second pass should not be a copy of the first sheet. |
| Curation key | Written to a separate sealed file; its sha256 is published with the sheets as a commitment. | The curator labels without seeing truth-version names, callsets or flip directions. |

## What the analysis outputs

| File | Content |
|---|---|
| `collection.json` | Records, failures, exclusions (engine errors with their error line), deviation D6 and D9 record-removal counts, stop rule |
| `gate.json` | §8.1 per callset and per sample (HG002 shown descriptively) |
| `hypotheses.json` | H2 (primary), H1, H3, and the H3 sensitivity analysis |
| `descriptive.json` | Q1/Q2 rates for every comparison and side, by context and H1 class; flip directions; link, unresolved and duplicate counts; technology groups; Q5 attribution |
| `variant_types.json` | Rates by variant type and indel length bin, per comparison |
| `curation_sheet_*.tsv`, `curation_manifest.json` | The blinded Q4 sheets and the commitment hash |

## Follow-up ML protection (§7.3)

- Rows from validation and test chromosomes (chr11–22) and from the 12 held-out callsets are only counted. None is ever written out.
- The curation pool is built from HG002, chr1–10 and non-held-out callsets only. The code checks this twice: once when the pool is extracted, and again before the draw.

## Where it runs

All of this runs in GitHub Actions; event rows are never processed on a workstation. Job artifacts are downloaded one at a time and deleted after extraction. Cost is $0: the repository is public, so Actions minutes and release storage are free.
