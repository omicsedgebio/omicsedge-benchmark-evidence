# S1 chr20 development pilot: results seen before freeze

Status: **DEVELOPMENT ONLY.** chr20 and four HG002 callsets, used to debug the pipeline. These are not confirmatory results and not Evidence Atlas evidence. They are recorded here so that the freeze is transparent about what had been seen. Under the protocol (section 7), chr20 is excluded from the confirmatory analysis.

Run: [51132717064](https://github.com/omicsedgebio/omicsedge-benchmark-evidence/actions/runs/51132717064) on `main` f13334e1, verdict-flip 0.4.0, identity rule `s1-gt-allele-exact/0.2.0`, hap.py 0.3.15 + RTG vcfeval 3.12.1 (Atlas v1 comparator lock). All input pins matched. Earlier pilot runs 51114175675, 51119249791 and 51123640160 drove the tool changes recorded in the protocol draft, section 16.

## Reconciliation with hap.py

TRUTH.TP, TRUTH.FN and QUERY.FP (SNP + INDEL, Filter=ALL) match hap.py's `summary.csv` exactly for K33QJ, Y8QR8 and 8H0ZB in both runs. For 32LOW, QUERY.FP differs by 1 (v4.2.1) and 6 (v5.0q). Those records have duplicate allele keys, which the tool keeps as `DUPLICATE` (unlinked) rather than counting twice.

## Shared-region verdict flips (primary quantity, H2)

| Submission | Technology (submission_methods.txt) | Query flips / core-linked events | Rate |
|---|---|---|---|
| K33QJ | Illumina, BWA + DeepVariant | 11 / 81,959 | 0.013% |
| 8H0ZB | Illumina, BWA + DeepVariant | 13 / 81,929 | 0.016% |
| 32LOW | Illumina + PacBio | 22 / 82,222 | 0.027% |
| Y8QR8 | PacBio, NanoCaller | 36 / 79,331 | 0.045% |

The median is 0.021%. The pre-registered H2 threshold is a median of at least 0.1%, or at least 1% in one of the five frozen Atlas contexts. The context arm was **not** measured in the pilot, because stratifications are not implemented yet. Truth-side flips: 1–2 of 81,722 per submission.

## Where v5.0q's extra FN and FP come from (descriptive)

The change from run A (v4.2.1) to run B (v5.0q), decomposed with the tool's attribution:

| Submission | TRUTH.FN | from regions only v5.0q covers | unresolved (`*` alleles) | truth-set change in shared regions | flips | QUERY.FP | from regions only v5.0q covers | flips |
|---|---|---|---|---|---|---|---|---|
| K33QJ | 560 → 2,482 (+1,922) | +1,826 (95.0%) | +92 | +4 | 0 | 196 → 943 (+747) | +742 (99.3%) | +5 |
| 8H0ZB | 595 → 2,776 (+2,181) | +2,076 (95.2%) | +102 | +3 | 0 | 188 → 995 (+807) | +804 (99.6%) | +3 |
| 32LOW | 249 → 1,702 (+1,453) | +1,314 (90.4%) | +135 | +4 | 0 | 109 → 991 (+882) | +873 (99.0%) | +2 |
| Y8QR8 | 4,097 → 12,102 (+8,005) | +7,661 (95.7%) | +318 | +25 | +1 | 1,322 → 1,812 (+490) | +494 (100.8%) | −4 |

"From regions only v5.0q covers" is net: B's `REGION_ONLY_IN_RUN` minus A's (A has regions that v5.0q does not cover). For 32LOW, 7 extra FP are duplicate-key records.

## Reading (development-only, four callsets, one chromosome)

- In these callsets, the large metric drops under v5.0q come almost entirely from what v5.0q adds (new benchmark regions, with their truth variants), not from re-judging calls that both benchmarks assess. Within the shared region, about 99.98% of query verdicts are unchanged.
- If this holds genome-wide, **H2 (the primary hypothesis) is likely not supported** by its median arm, and it would be reported as a negative result. The context arm is still untested.
- The decomposition itself is not a pre-registered outcome. It is added to the protocol before freeze as a descriptive outcome, marked as added after this pilot.

## Per-context shared-region flip rates (run 51137642735)

Membership rule as recorded in the protocol draft: overlap for each context; H1 `NON_DIFFICULT` means full containment in notinalldifficultregions.

| Submission | H1 DIFFICULT | H1 NON_DIFFICULT | Ratio | Highest single context |
|---|---|---|---|---|
| K33QJ | 10 / 18,382 (0.054%) | 1 / 63,577 (0.002%) | ~35× | TANDEM_REPEAT 7 / 4,528 (0.155%) |
| 8H0ZB | 12 / 18,360 (0.065%) | 1 / 63,569 (0.002%) | ~41× | TANDEM_REPEAT 7 / 4,522 (0.155%) |
| 32LOW | 21 / 18,639 (0.113%) | 1 / 63,583 (0.002%) | ~72× | TANDEM_REPEAT 12 / 4,532 (0.265%) |
| Y8QR8 | 34 / 16,169 (0.210%) | 2 / 63,162 (0.003%) | ~66× | TANDEM_REPEAT 15 / 4,183 (0.359%) |

Development reading: flips concentrate in difficult contexts (consistent with H1; the NON_DIFFICULT counts are 1–2 events, so the ratios are very imprecise). No context reaches the 1% of H2's context arm; the maximum is 0.36%. H2 thresholds are unchanged.
