# Study S1 pre-registration protocol v1.0

**Title:** How stable are germline small-variant benchmark verdicts? An event-level audit across truth-set versions and comparison engines.

**Programme:** OmicsEdge Evidence Atlas, Study S1
**Author:** Priyansh Pathak (OmicsEdge). No AI co-authors.
**Status:** **FROZEN 2026-12-22.** Approved by Priyansh Pathak. **Revision v1.0.1** (2026-12-22) adds deviations D1–D5, **revision v1.0.2** adds D6–D8 and **revision v1.0.3** adds D9–D10 (§13). Each was made before any flip rate or hypothesis quantity of the confirmatory data was seen.
- The lock is `docs/s1/s1_protocol.lock`, verified with `python scripts/s1/freeze_s1_protocol.py --check`. The git tag is `s1-protocol-v1.0`.
- After the freeze, every change is entered in the deviations log (§13).

**Supersedes:** `docs/s1/protocol_draft_v0.1.md`, which is kept unchanged as the decision history. Where the two differ, this file governs.
**Relation to Atlas v1:** v1.0.0 (DOI 10.5281/zenodo.23085673) and the M0 lock are **not modified**. S1 is a separate study and data release.

---

## 1. Background and prior art (checked 2026-12-22)

- **Verdicts are relative.** Benchmark verdicts (TP/FP/FN) depend on a truth-set version and a comparison engine; they are not absolute.
- **Truth version.**
  - GIAB v4.2.1 found 8× more FNs than v3.3.2 for a short-read callset (Wagner et al. 2022).
  - GIAB v5.0q (Olson et al., bioRxiv 10.64898/2026.09.23.752440v1, posted 2026-10-01) deprecates v4.2.1 for HG002. I read its full text from the PDF:
    - it compares the two versions by content and coverage only;
    - it evaluates 5 small-variant callsets against v5.0q only;
    - it curates 70 discrepancies per callset between v5.0q and that callset.
  - It does **not**:
    - re-score the same callsets against both versions;
    - report per-call verdict changes;
    - restrict to the shared region;
    - decompose metric change.
- **Comparison engine.**
  - Engine disagreement and its causes are documented: exact-match requirements, representation sensitivity, partial credit. See vcfdist (Nat Commun 2023, 10.1038/s41467-023-43876-x; Genome Biol 2024, 10.1186/s13059-024-03394-5), aardvark (bioRxiv 10.1101/2025.10.03.680257) and the GA4GH/GIAB best practices (Krusche et al. 2019).
  - S1 makes **no novelty claim for engine disagreement**. Its Q2 contribution is quantification: per-event engine flips across public callsets, measured in the same unit as truth-version flips.
- **Gap.** I found no work recording which individual verdicts change between truth versions for the same callsets within the shared benchmark region, decomposed against region expansion. Confidence: high for the v5.0q paper, medium overall. Not finding it is not proof it doesn't exist.

## 2. Questions

- **Q1 (primary).**
  - For public HG002 callsets, what fraction of benchmark events change verdict between GIAB v4.2.1 and v5.0q **inside the benchmark region both versions share**?
  - Where do these changes concentrate (genomic context, variant type, technology)?
- **Q2.**
  - With the truth set held fixed, how often do verdicts differ between hap.py + vcfeval and aardvark?
  - How does that compare with Q1 in the same unit?
- **Q4 (curation).** In a blinded random sample of Q1 flips, which verdict does public read and assembly evidence support?
- **Q5 (descriptive).** How does each callset's change in TRUTH.FN and QUERY.FP between v4.2.1 and v5.0q split into:
  - region expansion;
  - truth-set change in shared regions;
  - flips;
  - unresolved events?
- **Q3 (ML) is not part of S1.** It moved to a separate follow-up study (§7.3, §14).

## 3. Hypotheses, tests and decision thresholds

Thresholds were written before any pilot and are **unchanged** (§14.3).

**Common unit, unless stated otherwise:**
- per callset;
- **query side**;
- `SHARED` region;
- `LINKED` events with a core verdict (TP/FP/FN) in both runs.

Pool: the 62 confirmatory HG002 callsets (§4), chromosomes 1–22 without chr20.

| ID | Hypothesis | Test | Supported if |
|---|---|---|---|
| **H2 (primary)** | Truth-version flips are not negligible | Per-callset Q1 flip rate (identity rule `s1-gt-allele-exact/0.2.0`, hap.py). Per context: per-callset rate within each of the five contexts (§6.6) | The **median across callsets ≥ 0.1%**, **or**, for at least one of the five contexts, the **median across callsets of the per-context rate ≥ 1%**. Otherwise it is **reported as a negative result**. |
| H1 | Truth-version flips concentrate in difficult contexts | Pooled rate ratio: (Σ flips / Σ events in DIFFICULT) ÷ (Σ flips / Σ events in NON_DIFFICULT), over callsets. 95% percentile bootstrap resampling callsets, B = 10 000, seed 20261222 | Ratio ≥ 5 **and** CI lower bound > 1 |
| H3 | Engine flips are smaller than truth-version flips | Paired per callset in the allele-level unit `s1-allele-level/0.1.0`: truth-version rate (hap.py v4.2.1 vs v5.0q) vs engine rate (hap.py vs aardvark, v4.2.1 truth). One-sided Wilcoxon signed-rank test, alternative "engine < truth" | p < 0.05 |
| H5 | The newer truth is usually right | Q4 curation (§8.4). Proportion of decidable cases where the v5.0q verdict is supported; Wilson 95% interval | Lower bound > 50% |

- **Multiplicity.** H2 is the single primary outcome. H1, H3 and H5 are secondary and reported without correction, labelled as secondary. Everything else is descriptive or exploratory.
- **Always reported for H3:** the two-sided p-value, and the median paired ratio (engine ÷ truth) with a bootstrap CI (callsets resampled, B = 10 000, seed 20261222).
- **Development readings, disclosed (chr20, 4 callsets, §15):** H2 median 0.021%; H1 ratio about 35–72×; H3 engine ÷ truth 2.3–5.5×, the opposite of H3's direction. None of these changed a threshold or a rule.

## 4. Data (all public; no raw reads processed)

| Item | Source and pin | Terms |
|---|---|---|
| Truth Challenge V2 submission VCFs: 64 submissions × HG002/HG003/HG004 = 192 files | NIST mds2-2336. URL, size and sha256 per file in `data/s1/source/nist_submission_files.tsv`, plus a `.sha256` sidecar check | CC0 |
| Challenge hap.py results (`extended.csv`), 192 files | same record; `data/s1/source/nist_challenge_results_files.tsv` | CC0 |
| GIAB HG002 v4.2.1 GRCh38 VCF, TBI, BED (`noinconsistent`) | sha256 pinned from pilot run 51114175675 (GIAB publishes no checksums) | public |
| GIAB HG003/HG004 v4.2.1 GRCh38 VCF, TBI, BED | sha256 pinned from dry run 51154847093 | public |
| GIAB HG002 v5.0q GRCh38 small-variant VCF, TBI, BED | md5 from GIAB `checksum.md5` | public |
| GRCh38 no-alt analysis set (GCA_000001405.15) FASTA, FAI, GZI | md5 pins | public |
| Five Atlas v1 contexts (GIAB v3.6) | md5 pins from `data/phase2/context_beds.tsv` | public |
| Technology labels | `data/s1/technology_labels.tsv` from `submission_methods.txt` (sha256 pinned) | CC0 source |

All pins are in `config/s1/genome.json`. The code refuses a confirmatory run while any pin is missing.

**Eligibility.** No callset is chosen or dropped because of its performance. Exclusions are mechanical only, and each is listed with its reason:
- **Archive integrity:** ES3XW and J04SL have byte-identical HG002 VCFs. Their headers are identical and carry no provenance (run 51144917463), so both are excluded from HG002 (`EXCLUDED_ARCHIVE_INTEGRITY`). Both stay in HG003/HG004.
- **Header, per chromosome:** the contig must be declared with its GRCh38 length. Otherwise that chromosome is excluded for that callset, with the reason code from `check_vcf_header`. Bare names (`1`, `2`, …) are first renamed to `chr…` (deviation D2).
- **Digest:** any digest mismatch stops the job.

**Resulting pools:** HG002 62, HG003 64, HG004 64.

## 5. Configurations

| Axis | Levels | Samples |
|---|---|---|
| Truth version (Q1) | v4.2.1, v5.0q | HG002 |
| Engine (Q2) | hap.py 0.3.15 + RTG vcfeval 3.12.1 (Atlas v1 comparator lock, image digest pinned); aardvark v1.3.0 (`--preset small`, binary sha256 pinned) | HG002 (both truths); HG003/HG004 (v4.2.1) |

- **Engine scope.** vcfdist was dropped before freeze. It requires phased input, which most submissions lack, and it uses a different event unit.
- **Jobs.** One job per (sample, callset): 190 jobs, run one chromosome at a time (`docs/s1/genome_run.md`).

## 6. Definitions

1. **Region class** of an event's reference span:
   - `SHARED`: inside both truth versions' BEDs;
   - `A_ONLY_REGION` / `B_ONLY_REGION`: inside one only;
   - `BORDER`: straddles a boundary;
   - `OUTSIDE`: in neither.

   Only `SHARED` events count toward flip rates. Region-driven changes are scope changes, never flips.
2. **Identity.**
   - **Q1:** `s1-gt-allele-exact/0.2.0`, one key per record side: assembly, contig, POS, REF and the GT-carried ALT. Het-alt records are keyed by their sorted ALT pair.
   - **Q2 and the H3 pair:** `s1-allele-level/0.1.0`, one key per ALT allele. hap.py het-alt records are split into their two alleles, and flips on split keys are counted separately.
   - **Not linked:** spanning (`*`), symbolic, non-ACGTN and >2-ALT genotypes are `UNRESOLVED`, each with a reason code, and are always reported.
3. **Verdicts.** hap.py and aardvark `BD` values map to TP/FP/FN. N, UNK and IGN keep their own labels, and anything else maps to OTHER. Only core verdicts enter rates.
4. **Flip:** a `LINKED` `SHARED` event whose core verdict differs between two runs that differ in exactly one axis. The direction (e.g. `FP->TP`) is recorded.
5. **Attribution (Q5):** `verdict-flip` attribution 0.4.0. Each run's TP/FP/FN are assigned to exactly one of:
   - SAME_VERDICT;
   - FLIP_FROM_x;
   - NEWLY_ASSESSED;
   - EVENT_ONLY_IN_RUN;
   - REGION_ONLY_IN_RUN;
   - BORDER_OR_OUTSIDE;
   - UNRESOLVED;
   - DUPLICATE.
6. **Contexts.**
   - **The five contexts:** NON_DIFFICULT (notinalldifficultregions), HOMOPOLYMER, TANDEM_REPEAT, LOW_MAPPABILITY, SEGMENTAL_DUPLICATION.
   - **Membership:** an event is in a context if its span overlaps that context's BED.
   - **H1 classes:** an event is `NON_DIFFICULT` only if its span is fully inside notinalldifficultregions; every other event is `DIFFICULT`.
7. **Variant type**, from the identity key:
   - SNV: REF and ALT both 1 bp;
   - insertion: REF is 1 bp and ALT is longer, sharing the first base;
   - deletion: ALT is 1 bp and REF is longer, sharing the first base;
   - complex: everything else.

   Indel length bins: 1–5, 6–15, 16–49 bp.

## 7. Development vs confirmatory data

1. **Development: chr20 only.** That covers the four seeded pilot callsets (K33QJ, Y8QR8, 8H0ZB, 32LOW) and the two chr20 genome dry runs. These results are labelled development and excluded from every confirmatory table.
2. **Confirmatory:** chr1–22 without chr20, all eligible callsets. **No non-chr20 output exists before the freeze.** The code enforces this: confirmatory mode needs `stage: frozen`, full pins and a verified lock.
3. **Follow-up ML study protection.** These are fixed in `genome.json → follow_up_ml` and checked by code:
   - chromosome split: train chr1–10, validation chr11–16, test chr17, 18, 19, 21, 22;
   - held-out HG002 callsets: 12 drawn from the 58 non-pilot callsets with seed 20261223, listed in the config.

   S1 reports only aggregate tables for the test and validation chromosomes and for the held-out callsets. No per-event row of those is inspected before the follow-up protocol is frozen.

## 8. Analysis plan

### 8.1 Reproduction gate (before any hypothesis is evaluated)

- **HG003 and HG004.** The challenge scored these with blinded V4.2; S1 uses v4.2.1. For each callset, compare S1's hap.py results with the challenge `extended.csv`:
  - S1 side: summed over chr1–22 without chr20 (`happy_counts` in each job record);
  - challenge side: Type ∈ {SNP, INDEL}, Filter PASS, Subtype and Subset `*`;
  - metrics: recall and precision.
- **Gate passes** if, for each sample, the median absolute difference across callsets is ≤ 0.5 percentage points for each of the four metrics:
  - SNP recall;
  - SNP precision;
  - INDEL recall;
  - INDEL precision.
- **Outliers.** Callsets with any absolute difference > 2 pp are listed and explained.
- **On failure:** stop and investigate, then record the outcome in §13 before any further analysis.
- **HG002:** the same comparison is reported descriptively. The challenge's HG002 truth (v4.1 was available to participants) differs from v4.2.1, so it is not part of the gate.

### 8.2 Q1 and Q2 descriptive analysis

- **Flip rates per callset** for Q1, for Q2 (both truths) and for aardvark's own truth-version comparison (a cross-engine check of Q1). Both sides are shown; the query side is the headline.
- **Breakdowns:**
  - the five contexts and the H1 classes;
  - variant type and indel length bin;
  - technology label (`UNRESOLVED` kept as its own group);
  - flip direction.
- **Uncertainty:** 95% bootstrap CIs resampling callsets (B = 10 000, seed 20261222).
- **Always shown:** unlinked events (ONLY_A/ONLY_B), UNRESOLVED events with reason codes, and DUPLICATE events.
- **Sensitivity analyses (not confirmatory):**
  - H3 excluding split het-alt keys;
  - the engine comparison on v5.0q;
  - HG003/HG004 engine rates.
- **v5.0q engine caveat.** v5.0q regions exclude hap.py self-discrepancies, which may favour hap.py's consistency. The v5.0q engine comparison is reported as a sensitivity analysis only.
- **No rankings.** No caller or technology ranking; the rates describe comparator-relative behaviour.

### 8.3 Q5 attribution
- Report per callset and pooled.
- No hypothesis test.

### 8.4 Q4 blinded curation (H5)

- **Sample:**
  - **Pool:** query-side Q1 flips from HG002, chromosomes 1–10, non-held-out callsets (§7.3).
  - **Draw:** a **simple random sample of 200** from that pool, seed 20261224. Simple random sampling is used so the Wilson interval needs no weights.
- **Evidence:** public GIAB HG002 alignments (Illumina, HiFi, ONT) and the T2T-HG002 Q100 assembly. They are viewed by remote streaming only (igv.js); nothing is downloaded or processed locally.
- **Blinding:**
  - the curator sees the locus and the two verdicts as "X" and "Y", in a seeded random order;
  - no truth-version names are shown.
- **Labels:** supports X / supports Y / unsure. Unsure cases are reported, never dropped.
  - **Decidable cases:** those labelled X or Y.
  - **H5:** uses the decidable cases only.
- **Single curator:** Priyansh Pathak.
  - **Re-review:** a seeded 20% of cases (40, seed 20261225) are blind-reviewed again at least 14 days after the first pass.
  - **Agreement:** Cohen's kappa is reported.
  - The single-curator design is stated as a limitation.

## 9. Compute, storage and cost

- **Where:** GitHub-hosted standard runners on the public repo. Manual dispatch only; nothing runs on the Mac.
- **Pilot-based estimate:**
  - about 160 runner-hours, roughly 8 h of wall-clock time at 20 concurrent jobs;
  - about 30 GB of output.
- **Durable storage:** outputs go to GitHub release assets on a pre-release `archive/s1-confirmatory-<run>`, each file under 2 GiB. The released dataset goes to Zenodo.
- **Cost:** $0. Any spend needs the owner's approval.

## 10. Stop and re-scope rules

- **v5.0q terms or README** turn out to restrict this use: stop, and re-scope to the engine axis.
- **Reproduction gate** fails without an explanation: stop and investigate (§8.1).
- **Prior publication:** an event-level truth-version flip analysis is found already published: pause and reassess novelty.
- **Excessive job failure:** more than 10% of jobs fail mechanically. Fix the cause, re-run only the failed jobs with unchanged code, and log it in §13. Any code change is a deviation.

## 11. Outputs and publishing order

1. bioRxiv preprint, with this protocol and its lock hash as a supplement.
2. S1 data release on Zenodo (new DOI). Outputs are CC-BY-4.0; source data stay CC0; code is MIT.
3. Journal submission.
4. Website (Evidence Atlas page) via `/website-update`.
5. LinkedIn, after the preprint is live.

## 12. Integrity, COI and disclosure

- **Data:** public data only. No GSC/BC Cancer/PHSA data, code, workflows or know-how.
- **Where the work is done:** outside PHSA hours, on personal equipment.
- **Disclosure:** OmicsEdge is disclosed to PHSA **before** the preprint is posted.
- **Claims:** no clinical claims, and no caller or technology ranking.
- **AI:** AI assistance is disclosed where bioRxiv or the journal policy requires it. No AI authorship.

## 13. Deviations log (after freeze)

| Date | Section | Change | Reason | Before or after seeing confirmatory results? |
|---|---|---|---|---|
| 2026-12-22 | §4, §9 | **D1.** Downloads retry on every curl error (`--retry-all-errors`). | In run 51162981859, job HG002/CN36L failed when the NIST server closed an HTTP/2 stream (curl exit 92), which `--retry` does not retry. Mechanical. | Before. Only job status and log lines were read. |
| 2026-12-22 | §4 | **D2.** If a query VCF header declares bare chromosome names (`1`…`22`, `X`, `Y`, `MT`) and no `chr` names, the VCF is renamed to `chr…` (`bcftools annotate --rename-chrs`) before the header check. The GRCh38 length check is unchanged. The rename is recorded per callset. | In run 51162981859, HG002/0GOOR had every chromosome excluded as `EXCLUDED_CONTIG_NAMING`. Naming is not a reference-build difference, and excluding on it would drop GRCh38 callsets for no scientific reason. It applies to every callset alike and is blind to performance. | Before. Only exclusion reason codes were read. |
| 2026-12-22 | §8.2, §10 | **D3.** A job that compares no chromosome is reported as `S1_JOB_EXCLUDED_ALL_CONTIGS`, not as a pass, and its reasons are shown in the job summary. It does not count as a mechanical failure under §10. | Run 51162981859 reported such a job as a pass. Reporting only. | Before. |
| 2026-12-22 | §4 | **D5.** The dry run adds a header-only survey of all 190 query VCFs (`scripts/s1/header_survey.py`). It applies D2 and the frozen header check per chromosome and records which chromosomes each callset would contribute, and why. No variant record is read. | Find any other mechanical eligibility problem before the confirmatory run rather than during it. | Before. |
| 2026-12-22 | §7, §9 | **D4.** Run 51162981859 is cancelled and **none of its outputs are used or inspected**. All 190 jobs are re-run from the v1.0.1 commit, so every job uses the same code. | Consistency across jobs after D1–D3. | Before. No result files of that run were opened. |
| 2026-12-22 | §4, §6 | **D6.** Before comparison, records whose REF contains any base other than A/C/G/T (IUPAC codes such as `R`, or `N`) are removed from the truth and query VCFs. The count is recorded per chromosome and file (`non_acgt_ref_removed`). Every job self-tests the filter on the runner at start-up and stops if it misbehaves. | In run 51169463618, HG002/0GOOR and HG002/BARQS both failed on chr1 against v5.0q: vcfeval aborted with "Records at chr1:248755122 disagree on what the reference bases should be! (R != N)". Such records have no defined reference allele, so they cannot be benchmarked. The filter applies to every file and is blind to performance. | Before. Only error logs were read. |
| 2026-12-22 | §7, §9 | **D7.** Run 51169463618 is cancelled. None of its outputs are used, and all 190 jobs are re-run from the v1.0.2 commit. **Disclosure:** while diagnosing, the tail of the HG002/0GOOR chr1 aardvark log showed aardvark's own chr1 summary against v4.2.1 (recall 0.989, precision 0.980). No flip count, flip rate or hypothesis quantity was seen. | Consistency across jobs after D6. | Before any hypothesis quantity was seen. One aggregate engine metric for one callset and one chromosome was seen, as disclosed. |
| 2026-12-22 | §10 | **D8.** From the v1.0.2 run onward, a further mechanical failure is handled without cancelling the run. The cause is fixed and logged, and **only the failed jobs** are re-run, provided the fix's trigger condition is recorded as absent in every job that already passed (for example a D6-style count of 0). Otherwise all jobs are re-run. | Avoids repeated full re-runs while keeping every job on equivalent code. | Before. |
| 2026-12-22 | §4, §6 | **D9.** (a) Records with an ALT allele identical to REF (invalid VCF) are removed from the truth and query VCFs before comparison and counted per chromosome and file (`alt_equals_ref_removed`), like D6. A record is counted once, under the first rule it breaks. (b) The D6 and D9 rules are applied in Python on the text records instead of a bcftools expression; the D6 rule is unchanged, and the runner self-test now covers both rules. The bcftools expression printed one debug line per record, which made each job log about 550 MB. (c) If hap.py or aardvark exits with an error on one chromosome, that chromosome is excluded for that callset as `EXCLUDED_ENGINE_ERROR`, with the engine, truth and error line recorded, instead of failing the whole job. No rows of that chromosome are written. Every such exclusion is listed in the results. If no chromosome of a job is compared and any was lost to an engine error, the job counts as a mechanical failure (§10), not as an exclusion, so a broken engine cannot pass as data. | In run 51178827513, HG002/CZA1Y failed on chr6: vcfeval (inside hap.py) aborted with "VCF record ALT allele with ID 1 is the same as REF" at chr6:28719765 (C/C). The record is invalid and cannot be benchmarked, and a re-run with the same code fails the same way. (c) stops one malformed record from removing a whole callset; the exclusion is mechanical and blind to performance. | Before. Only the job status and the chr6 hap.py error log were read. |
| 2026-12-22 | §7, §9 | **D10.** Run 51178827513 is cancelled. None of its outputs are used, and all 190 jobs are re-run from the v1.0.3 commit. D8 does not apply: the jobs that had passed did not record the D9 trigger, so its absence there cannot be shown. | Every job on the same code. | Before. No result file of that run was opened; only job statuses, output sizes and one error log were read. |

## 14. Decisions (all made by Priyansh Pathak, 2026-12-22, before freeze)

1. **Home:** Atlas Study S1 in `omicsedge-benchmark-evidence`. M1B and later milestones are paused; M0 is untouched.
2. **Engines:** hap.py + vcfeval and aardvark. vcfdist was dropped.
3. **Thresholds:** unchanged from the draft. They were written before the pilot and not altered after its results.
4. **Licence:** outputs CC-BY-4.0. **Storage:** Zenodo plus GitHub release assets, $0.
5. **Curation:** a single curator (the owner), with a 20% blinded re-review.
6. **ML:** Q3/H4 moved to a follow-up study, with its split and held-out callsets fixed now (§7.3). Full engine event rows are kept for it.
7. **Duplicate file:** ES3XW/J04SL are excluded from HG002.
8. **PHSA disclosure:** made before the preprint.
9. **Tightened at v1.0 (operational detail; no threshold changed):**
   - **H2 context arm:** now uses the **median across callsets** per context.
   - **H1:** ratio of pooled rates, with a fixed bootstrap.
   - **H3:** one-sided Wilcoxon test in the allele-level unit.
   - **Reproduction gate:** made computable, with HG003/HG004 against the challenge's V4.2 results.
   - **Curation sample:** changed from stratified to a simple random sample, so H5's interval is unweighted; it is drawn from chr1–10 only.
   - **HG002-training sensitivity analysis (proposed in the draft):** **dropped.** Per-callset training labels cannot be assigned reliably from the challenge metadata. HG002 v4.1 was available to every participant, so this stays a stated limitation, and HG003/HG004 serve as the blinded comparison for Q2.

## 15. Development results seen before freeze (disclosed)

- **Pilot runs, all chr20 with 4 callsets:**
  - 51114175675, 51119249791, 51123640160, 51132717064, 51137642735: Q1, attribution and contexts;
  - 51144917463 and 51150869808: engines and the H3 pair.
- **Genome dry runs (chr20, 3 jobs):** 51154847093 and 51157751877.
- **Summary of what was seen:**
  - Q1 median 0.021% (query side);
  - DIFFICULT 0.054–0.210% vs NON_DIFFICULT 0.002–0.003%;
  - 90–100% of v5.0q's extra FN/FP came from region expansion;
  - engine ÷ truth 2.3–5.5×;
  - aardvark's own Q1 counts agreed with hap.py's.
- Details: `docs/s1/chr20_pilot_results.md`.

## Post-freeze code and documents

- **Locked:** the files covered by the lock. Changing any of them is a deviation (§13).
- **Written after the freeze, outside the locked paths:**
  - the analysis code that computes §3 and §8 from the job outputs (`src/evidence_atlas/s1_analysis/`, `scripts/s1_analysis/`);
  - the archive workflow that copies job outputs to release assets (`.github/workflows/archive_s1_confirmatory.yml`);
  - results documents (`docs/s1/results/`).
- **What that code may do:** implement the frozen definitions exactly. It may not change a unit, a denominator, a threshold, a seed or a sample.
- **Publication:** all of it is published with the release, so the implementation can be checked against this protocol.

## Appendix: where things are

| What | File |
|---|---|
| Config and pins | `config/s1/genome.json` (built by `scripts/s1/build_genome_config.py`) |
| Pilot config | `config/s1/chr20_pilot.json` |
| Code | `src/evidence_atlas/s1/`, `scripts/s1/` |
| Workflows | `.github/workflows/s1_chr20_pilot.yml`, `s1_genome.yml` |
| Freeze | `scripts/s1/freeze_s1_protocol.py`, lock `docs/s1/s1_protocol.lock` |
