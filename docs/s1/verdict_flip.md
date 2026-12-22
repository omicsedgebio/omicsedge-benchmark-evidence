# S1 verdict-flip tool

Status: **in development**. Part of Evidence Atlas Study S1 (protocol `docs/s1/protocol_draft_v0.1.md`, draft, not frozen). There are no S1 results yet. Atlas v1.0.0 and the M0 lock are unchanged.

## What it does
It compares two hap.py benchmark runs of the **same query callset** under two configurations, A and B (e.g. GIAB v4.2.1 vs v5.0q truth). For every TRUTH-side and QUERY-side allele it reports the verdict in A, the verdict in B, a region class, and whether the verdict changed.

## Rules
| Rule | Why |
|---|---|
| Decisions are kept raw and mapped with the Atlas v1 vocabulary (TP/FP/FN/N/UNK/IGN, else OTHER) | Same semantics as v1; nothing coerced |
| Only TP/FP/FN changes are a `FLIP`. A change involving N/UNK/IGN/OTHER is an `ASSESSMENT_CHANGE`. | Benchmark-region expansion must not be counted as a verdict flip |
| Linking across runs uses the exact allele key `assembly\|contig\|POS\|REF\|ALT`, taking the ALT from the side's own genotype | hap.py merges truth and query alleles into one record. The GT says which allele a side carries. |
| GT with more than one distinct ALT, or symbolic or non-ACGTN alleles, gives `UNRESOLVED` | No representation equivalence is inferred (same as v1) |
| The same allele twice in one run gives `DUPLICATE`, which is not linked | Fail closed |
| Truth-side alleles present in only one run are `ONLY_A`/`ONLY_B`, which means the truth set changed, not a flip | Separates truth-set change from verdict change |
| Region class (`SHARED`, `A_ONLY_REGION`, `B_ONLY_REGION`, `BORDER`, `OUTSIDE`) uses each run's benchmark BED, 0-based half-open | Flip rates are reported for `SHARED` only |
| Outputs are sorted and byte-deterministic. `summary.json` records input SHA-256 and file names, never local paths. | Reproducibility and provenance |

**Flip-rate denominator:** `LINKED` events in `SHARED` whose verdicts are TP/FP/FN in both runs, counted per side.

## Usage
```bash
python scripts/s1/verdict_flip.py \
  --a A.vcf.gz --a-label v4.2.1 --a-regions A.bed \
  --b B.vcf.gz --b-label v5.0q  --b-regions B.bed \
  --out-dir OUT
```
Outputs: `OUT/events.tsv` (one row per side × allele) and `OUT/summary.json` (counts, SHARED flip rates, flip directions, input hashes).

**Real data runs only in approved cloud runners (GitHub Actions), never on the Mac.** Unit tests use tiny synthetic fixtures: `python -m pytest tests/s1`.

## Not yet supported (planned)
- vcfdist and aardvark output adapters (engine axis, protocol Q2). Each needs its output format verified first.
- Parquet output and stratification (genomic-context) annotation of rows.

## Identity rule `s1-gt-allele-exact/0.2.0` (tool 0.3.0)

A side's key is built from the ALT *sequence(s)* its genotype carries, never from ALT indices (hap.py merges both sides' alleles into one record, so indices differ between runs). One distinct ALT (`0/1`, `1/1`) gives `ASM|contig|POS|REF|ALT`. A het-alt (`1/2`) gives `ASM|contig|POS|REF|ALT1,ALT2` with the ALTs sorted, so one record-side stays one event, matching hap.py's single verdict for it. Rule 0.1.0 left het-alts unresolved: in the chr20 pilot (run 51119249791) that was all 1,459 unresolved truth events in shared regions.

## Unresolved reasons

Every `UNRESOLVED` row carries an `unresolved_reason`. `summary.json` counts them by side, region class, run (A or B), reason and raw BD.

| Reason | Meaning |
|---|---|
| `GT_NO_ALT` | the side's genotype carries no ALT allele (e.g. `0/0`, `./.`) |
| `GT_MULTI_ALT` | more than two distinct ALT alleles |
| `GT_BAD_INDEX` | the genotype points to an ALT that is not in the record |
| `SPANNING_ALT` | the carried ALT is `*` |
| `SYMBOLIC_ALT` | the carried ALT is symbolic (`<DEL>`) or a breakend |
| `NON_ACGTN` | REF or ALT has characters other than ACGTN |

Reasons are diagnostic only. They do not change which events are linked. Changing which classes are keyed changes the identity rule version and is recorded in the protocol before freeze.

## Attribution (tool 0.4.0)

`summary.json["attribution"]` splits each run's TP, FP and FN counts per side by where they come from, relative to the other run. Every event lands in exactly one category, so the categories add up to that run's total.

| Category | Meaning |
|---|---|
| `SAME_VERDICT` | shared region, linked, same verdict in both runs |
| `FLIP_FROM_<v>` | shared region, linked, the other run gave core verdict `<v>` |
| `NEWLY_ASSESSED` | shared region, linked, the other run gave a non-core decision (e.g. `UNK`) |
| `EVENT_ONLY_IN_RUN` | shared region, but the event exists only in this run (e.g. a truth variant added or removed) |
| `REGION_ONLY_IN_RUN` | inside this run's benchmark regions only |
| `BORDER_OR_OUTSIDE` | straddles a region boundary, or outside both region sets |
| `UNRESOLVED` / `DUPLICATE` | cannot be keyed or linked (see above) |

This separates "the benchmark re-judged the same calls" from "the benchmark covers new regions or new truth variants". The pilot lists these totals next to hap.py's own TRUTH.TP, TRUTH.FN and QUERY.FP. They are counted at different granularity (per record-side here, per variant in hap.py), so small differences are expected and reported, not hidden.
