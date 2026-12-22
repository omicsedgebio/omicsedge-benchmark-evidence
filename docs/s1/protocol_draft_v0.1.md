# Pre-registration protocol: draft v0.1, NOT FROZEN

> **Superseded by [`protocol_v1.0.md`](protocol_v1.0.md) (2026-12-22).** Kept unchanged below as the decision history.

**Working title:** How stable are germline small-variant benchmark verdicts? An event-level audit across truth-set versions and comparison engines, with a calibrated model of verdict fragility.

**Programme:** OmicsEdge Evidence Atlas: Study S1 (working name; your decision, see §14)
**Author:** Priyansh Pathak (OmicsEdge). No AI co-authors.
**Status:** Draft for review, 2026-12-22. Nothing here has been run. Results don't exist yet. Once frozen, this file is hashed, and any later change goes into a dated deviations log (§13).
**Relation to Atlas v1:** v1.0.0 (DOI 10.5281/zenodo.23085673) and the M0 lock are **not modified**. S1 is a new, separately versioned study and data release.

---

## 1. Background and gap (summary; see `research/evidence-atlas-assessment.md`)
- Benchmark verdicts (TP/FP/FN) are relative to a truth-set version and a comparison engine, not absolute.
- **Truth version:** GIAB v4.2.1 found 8× more FNs than v3.3.2 for a short-read callset (Wagner et al. 2022). NIST states v4.2.1 "is deprecated for HG002 by v5.0q" (Olson et al., bioRxiv 2026.09.23.752440).
- **Comparison engine:** vcfdist reports that vcfeval results depend on variant representation (Nat Commun 2023). Aardvark is 99.63–99.99% concordant with hap.py in aggregate (bioRxiv 2025).
- **Gap (medium confidence, two search passes):** all prior work reports aggregate changes. None found records which individual verdicts flip, in which genomic contexts and technologies, and whether flips can be predicted.

## 2. Questions
- **Q1 (primary).** For public HG002 callsets, what fraction of benchmark events change verdict between GIAB v4.2.1 and v5.0q **within the benchmark region both versions share**? How does that fraction vary by genomic context, variant type and sequencing technology?
- **Q2.** With the truth set held fixed, how often does the verdict change between comparison engines (hap.py with vcfeval, vcfdist, aardvark)? Same breakdowns as Q1.
- **Q3 (ML). Moved to a follow-up study before freeze (§16); not part of S1.** Can a model predict *which* verdicts are fragile from features available **before** benchmarking? Does it beat a context-only baseline on held-out chromosomes and held-out submissions, with calibrated probabilities and controlled abstention?
- **Q4 (curation).** In a blinded random sample of flips, which verdict do the read evidence and the assemblies support?

## 3. Pre-registered hypotheses and decision thresholds
All thresholds are **proposed** and must be confirmed by you before freezing.

| ID | Hypothesis | Test | Supported if |
|---|---|---|---|
| H1 | Truth-version flips concentrate in difficult contexts | Flip rate in the union of GIAB difficult strata vs `notinalldifficultregions`, per submission, then pooled | Rate ratio ≥ 5 and the 95% bootstrap CI (resampling submissions) excludes 1 |
| H2 | Truth-version flips aren't negligible | Shared-region flip rate per submission | Median across submissions ≥ 0.1% of events, **or** ≥ 1% of events in at least one of the five frozen Atlas contexts. **If not met, report as a negative result.** |
| H3 | Engine flips are smaller than truth-version flips | Paired per-submission comparison (Q1 vs Q2 rates, HG002) | Wilcoxon signed-rank p < 0.05 with engine rate < truth rate |
| H4 | *(moved to the follow-up study, §16)* Fragility is predictable beyond context | Held-out AUPRC of the main model minus the context-only baseline | Difference > 0 with 95% CI excluding 0 on the final test split |
| H5 | Newer truth is usually right | Blinded curation of sampled truth-version flips | Lower 95% bound of "v5.0q supported" > 50% among decidable cases |

The primary outcome is **H2 on the shared region**. H1 and H3–H5 are secondary. No other hypothesis tests will be reported as confirmatory. Anything else is labelled exploratory.

## 4. Data (all public; no raw reads processed)

| Item | Source | Terms | Notes |
|---|---|---|---|
| Truth Challenge V2 submissions: 64 submissions × HG002/HG003/HG004 = **192 VCFs (29.7 GB)** | NIST [mds2-2336](https://data.nist.gov/pdr/lps/ark:/88434/mds2-2336) | **CC0** (checked in the README) | Verify against `vcf.md5s`. Metadata: `submission_methods.txt` (team, mapper, caller, versions). |
| Original challenge benchmarking (hap.py `extended.csv`, GA4GH v2.0 strata) | same archive (449 files) | CC0 | Used only for reproduction checks (§8.1), not as results |
| GIAB HG002/HG003/HG004 **v4.2.1** GRCh38 VCF + BED | GIAB FTP | public | Exact file names and SHA-256 recorded at freeze |
| GIAB HG002 **v5.0q** GRCh38 small-variant VCF + BED | GIAB FTP (v5.0q directory) | public; **README usage instructions not yet read** | Must read the README and preprint §Methods before freezing (§14) |
| GIAB stratifications | [usnistgov/giab-stratifications](https://github.com/usnistgov/giab-stratifications) | public | Primary: the five frozen Atlas v1 contexts (v3.6). Secondary: the full v3.6 set. |
| GRCh38 reference | GIAB-recommended GRCh38 analysis set | public | **Verify** that submission VCF headers match it (§14) |

**Eligibility:** all 64 submissions are included. A VCF is excluded only if it fails a mechanical check: unreadable, wrong reference/contigs, or md5 mismatch. Exclusions are listed with reasons. **No submission is chosen or dropped based on its performance.**

**Technology label per submission** (Illumina, PacBio HiFi, ONT, multi-technology) comes from the challenge manuscript or metadata, recorded with its source. Where it's unclear it stays `UNRESOLVED`, never guessed.

## 5. Benchmark configurations

A **configuration** is (sample, truth version, engine, engine version, parameters). Each configuration × submission is one Atlas **BENCHMARK_RUN**.

| Axis | Levels | Samples |
|---|---|---|
| Truth version (Q1) | v4.2.1, v5.0q | HG002 only (v5.0q is HG002-only) |
| Engine (Q2) | hap.py 0.3.15 + RTG vcfeval 3.12.1 (Atlas v1 versions); vcfdist (version pinned at freeze); aardvark (version pinned at freeze) | HG002 (both truths), HG003/HG004 (v4.2.1) |

That's 64 submissions × [HG002: 2 truths × 3 engines + HG003/HG004: 1 truth × 3 engines × 2] = **768 benchmark runs**, split by chromosome for compute.

- Engine parameters follow each tool's documented recommended usage. vcfdist needs phased input. Unphased submissions are run with documented vcfdist settings, or recorded as `NOT_EVALUATED` for vcfdist, never silently dropped.
- Containers and binaries are pinned by digest.

## 6. Definitions

- **Region classes (per position):** `SHARED` (inside both the v4.2.1 and v5.0q benchmark BEDs), `V5_ONLY`, `V4_ONLY`, `OUTSIDE`. **Only `SHARED` counts toward truth-version flip rates.** Changes caused by benchmark-region expansion are reported separately as *scope change*, never as a flip.
- **Event:** one call or truth record as classified in one BENCHMARK_RUN. This is the Atlas v1 run-scoped event concept.
- **Verdict vocabulary:**
  - Core: `TP`, `FP`, `FN`.
  - Engine-specific outcomes (e.g. genotype mismatch, partial credit, vcfdist distance-based states) are stored **raw**, then mapped to the core vocabulary by an explicit, frozen mapping table.
  - Unmappable outcomes become `UNMAPPED`, never coerced.
- **Cross-run event linking:** uses Atlas exact normalized allele identity (assembly, contig, normalized start/end, REF, ALT). Query-side calls link by the submission's own allele. Truth-side records link across truth versions only by exact identity. Anything else is `UNRESOLVED` (representation equivalence isn't inferred; same rule as Atlas v1).
- **Flip:** a linked event whose core verdict differs between two configurations that differ in exactly one axis. Flip direction is recorded (e.g. `FP→TP`).
- **Flip rate:** flips ÷ linked events in the comparison, per submission. Unresolved and unmapped events are reported separately in every table.

## 7. Development vs confirmatory data (prevents tuning on results)
- **Development chromosome: chr20** (the same chromosome as Atlas v1 Phase 1). The pipeline, mappings and feature code are built and debugged on chr20 only, using **four** submissions picked by a seeded random draw. These results are labelled *development* and excluded from confirmatory tables.
- **Freeze:** after the chr20 pilot, the protocol, code commit, container digests and mapping tables are hashed and frozen **before** any non-chr20 output is produced.
- **Confirmatory analysis:** chr1–22 excluding chr20, all eligible submissions.

## 8. Analysis plan

### 8.1 Reproduction check (gate)
For HG002 with v4.2.1 and hap.py, recompute aggregate SNP/INDEL precision and recall and compare with the challenge's own `extended.csv`. Note that the challenge used v4.1 truth and v2.0 strata, so values aren't expected to match exactly. **Gate:** a documented difference explained by the truth and strata versions. An unexplained difference > 0.5 percentage points in recall or precision means stopping to investigate.

### 8.2 Q1/Q2 descriptive analysis
- Flip rates per submission, with bootstrap CIs (resampling submissions).
- Broken down by: five frozen contexts (plus secondary full strata), variant type (SNV, insertion, deletion, complex), indel length bins, technology, caller family and flip direction.
- Tests for H1–H3 as in §3.
- Scope-change tables reported separately.

### 8.3 Q3 verdict-fragility model (moved to a follow-up study; kept here as its starting design, §16)
- **Unit:** a query-side or truth-side event in the `SHARED` region that is linked across both truth versions (HG002).
- **Label:** `fragile = 1` if its core verdict differs between v4.2.1 and v5.0q under hap.py. Secondary label: differs across any engine.
- **Features:** pre-benchmark only. **No truth-derived feature, and no engine output.**
  - variant type and length; REF/ALT composition;
  - reference-derived local context (homopolymer and tandem-repeat length, GC, distance to nearest repeat);
  - GIAB stratification membership;
  - call density and distance to the nearest other call;
  - submission technology and caller family;
  - QUAL, GT, GQ, DP where present, with an explicit missingness indicator, because they vary across callers.
- **Splits:**
  - training on chr1–10, validation on chr11–16, **final test on chr17, 18, 19, 21, 22**, touched once;
  - additionally, **13 of 64 submissions** (about 20%, seeded random) are held out from training and validation entirely;
  - the test reports both unseen chromosomes and unseen submissions.
- **Models:**
  - (a) context-only baseline: logistic regression on stratification flags;
  - (b) logistic regression on all features;
  - (c) gradient-boosted trees (scikit-learn HistGradientBoosting).
  - Hyperparameters are tuned on validation only.
- **Calibration and abstention:** isotonic calibration on validation. Split-conformal selective classification on validation, with a target error α = 0.10 for the "fragile / not fragile" decision. Reported as coverage vs risk.
- **Metrics (test):** AUPRC (primary for H4), AUROC, Brier score, expected calibration error, and abstention rate at α. Bootstrap CIs resample genomic blocks of 1 Mb to respect local correlation.
- **Negative result accepted:** if H4 fails, report it as is. No feature or model search after the test split has been opened.

### 8.4 Q4 blinded curation
- **Sample:** 200 truth-version flips (seeded random, stratified by the five contexts × flip direction).
- **Evidence:** reviewed in a browser, using public GIAB HG002 alignments (Illumina, HiFi, ONT) and the T2T-HG002 Q100 assembly. Remote streaming only (igv.js); nothing is downloaded or processed locally.
- **Blinding:** the curator doesn't see which truth version made which call.
- **Labels:** supports call A / supports call B / unsure. Wilson CIs. Unsure cases are reported, not dropped.

## 9. Compute, storage and cost
- **Where:** GitHub Actions standard hosted Linux runners in a public repo. `workflow_dispatch` only; no cron. **Nothing runs on the Mac.**
- **Job unit:** (submission, sample, chromosome group, configuration). Each job has caps on time, input size and output size.
- **Storage:**
  - Per-run event tables are Parquet.
  - Stable events (same verdict in all configurations) are kept as **counts per stratum**, not rows.
  - All non-stable events are kept as rows.
  - Run artifacts last 14 days. Durable outputs go to a Zenodo release at the end, and to a storage location you choose for the intermediates (decision §14).
- **Pilot first:** chr20 × 4 submissions × all configurations. Record wall time and output size, then extrapolate before scaling. **Go/no-go:** projected total runner time and storage must fit the free tier, with a 2× margin.
- **Budget:** target **$0**. Proposed ceiling for this study: **CAD $20** (only if a paid storage bucket is needed). Your approval is needed before any spend.

## 10. Stop / re-scope rules
- The v5.0q README or terms restrict this use: stop, and re-scope to the engine axis only.
- The pilot projects beyond free-tier limits: reduce to a fixed random subset of submissions (seeded, decided before seeing results) or a fixed chromosome set.
- An event-level truth-version flip analysis is found already published (for example by the GIAB team): pause, reassess novelty, and consider contacting the authors about collaborating.
- The reproduction gate fails without an explanation: stop and investigate before continuing.

## 11. Outputs and publishing order
1. bioRxiv preprint (Methods + Results + this protocol as a supplement, with its frozen hash).
2. **Atlas S1 data release:** new Zenodo DOI, separate from v1; data CC0 or CC-BY (decision §14); code MIT.
3. Journal submission (candidates: *Bioinformatics*, *NAR Genomics and Bioinformatics*, *Genome Biology*; your choice).
4. Website: Evidence Atlas page update and an Explorer "verdict stability" view, via `/website-update`.
5. LinkedIn, after the preprint is live.

## 12. Integrity, COI and disclosure
- Public data only. **No GSC/BC Cancer/PHSA data, code, workflows or know-how.**
- Work is done outside PHSA hours on personal equipment.
- **Disclose OmicsEdge to PHSA before posting the preprint** (research/conflict-of-interest-check.md).
- No clinical claims. Verdicts are comparator-relative observations, not truth about patients or callers. No caller or technology ranking or "best tool" claims; the same rule as Atlas v1.
- AI assistance is disclosed if the journal or bioRxiv policy requires it. No AI authorship.

## 13. Deviations log (after freeze)
| Date | Section | Change | Reason | Before or after seeing confirmatory results? |
|---|---|---|---|---|

## 14. Decisions (recorded 2026-12-22)
Decided by Priyansh Pathak on Claude's recommendations, after the chr20 development pilot (runs 51114175675, 51119249791, 51123640160):
1. **Home:** Atlas Study S1 inside `omicsedge-benchmark-evidence`.
2. **Roadmap:** M1B and later Atlas milestones are **paused** while S1 runs. M0 files are untouched; M1A is complete and archived.
3. **Thresholds:** the §3 thresholds (0.1% / 1% / 5× / 50%) are kept **unchanged**. They were written before the pilot and were not altered after its results were seen.
4. **Data licence for S1 outputs:** **CC-BY-4.0**. Source data remain CC0.
5. **Storage:** Zenodo for the released dataset, GitHub Releases for run archives; $0.
6. **Curation:** Priyansh Pathak is the **single curator**; no second independent curator is available. Mitigation: a blinded re-review of a seeded-random 20% of the curated flips, at least two weeks after the first pass, with intra-curator agreement (Cohen's kappa) reported. The single-curator design is stated as a limitation.
7. **PHSA disclosure:** made **before** the preprint is posted.

## 15. Verification steps still open (I do these before freezing)
- Read the v5.0q README and preprint Methods: file names, GRCh38 availability, exclusions, recommended stratification version.
- Confirm the submission VCFs' reference and contigs from headers, by reading the headers remotely, not downloading full files.
- Get the per-submission technology labels from the challenge manuscript.
- Confirm vcfdist and aardvark versions, licences, and vcfdist's phasing requirement.
- Confirm current GitHub Actions free-tier limits for public repos.
- Re-run the prior-art search right before freezing.

## 16. Pre-freeze amendments to v0.1 (2026-12-22)
- **Duplicate submission.** The NIST record lists J04SL and ES3XW HG002 VCFs with identical size and sha256. Rates are computed over unique callsets, deduplicated by sha256 (first ID in sorted order kept, both IDs recorded). HG002 pool: 63 unique callsets. Check HG003/HG004 the same way.
- **HG002 training-sample caveat.** In Truth Challenge V2, HG002 and its v4.x benchmark were available to participants, while HG003/HG004 were blinded (to verify against the challenge paper). The v4.2.1-vs-v5.0q comparison (Q1) is HG002-only, so tuning toward v4.x could inflate v4.2.1 agreement. Proposed handling: (a) state it as a primary limitation; (b) pre-register a sensitivity analysis that compares flip rates between submissions whose methods report HG002-specific training or tuning and those that don't, with labels taken from `submission_methods.txt` and the paper, `UNRESOLVED` where unclear.
- **v5.0q status.** GIAB's README calls v5.0q a draft, assembly-based benchmark under active development. The file md5s are pinned. If GIAB revises the files before freeze, the pinned version is used and the change is recorded.
- **Pilot selection fixed.** Seed 20261222 and k=4 over the deduplicated pool give K33QJ, Y8QR8, 8H0ZB, 32LOW (`config/s1/chr20_pilot.json`).
- **Reference build.** Atlas v1 already admitted these submissions as GRCh38 (`data/phase2/admitted_sources.tsv`). The pilot also checks each header for chr20 at the GRCh38 length.
- **Identity rule 0.2.0 (proposed by Claude 2026-12-22; approved when merged).** Pilot run 51119249791: 100% of unresolved shared-region events were `GT_MULTI_ALT` (het-alt), 729/730 truth (runs A/B) and 86–252 query per submission, mostly TP in both runs. Het-alt record-sides are now keyed by their sorted ALT pair, which keeps one event per record-side (hap.py gives one verdict per record-side). Per-allele splitting was rejected because it double-counts. Spanning `*`, symbolic, non-ACGTN and >2-ALT genotypes stay `UNRESOLVED` with a reason, and are reported.
- **Added after the chr20 pilot (run 51132717064), before freeze:** (a) **Q5 (descriptive, pre-registered from here on):** decompose each callset's change in TRUTH.FN and QUERY.FP between v4.2.1 and v5.0q into region expansion, truth-set change in shared regions, unresolved, and flips (verdict-flip attribution 0.4.0); report per submission and pooled, with no hypothesis test. (b) The pilot median shared-region query flip rate was 0.021% (4 callsets, chr20), below the H2 median threshold; H2's thresholds are **not** changed as a result. (c) Required before freeze: implement the five frozen Atlas v1 contexts (GIAB v3.6 stratifications) for H1 and H2's context arm, and verify the remaining §15 items. Pilot results seen before freeze: `docs/s1/chr20_pilot_results.md`.
- **Context membership rule (pre-registered before freeze, 2026-12-22).** The five Atlas v1 contexts (GIAB v3.6 GRCh38: notinalldifficultregions, AllHomopolymers_ge7bp_imperfectge11bp_slop5, AllTandemRepeats, lowmappabilityall, segdups) use the official md5 pins from `data/phase2/context_beds.tsv`. An event is in a context if its reference span overlaps the context BED (contexts overlap each other). For H1, `NON_DIFFICULT` requires full containment in notinalldifficultregions; every other event is `DIFFICULT`. Denominator: shared-region, linked, core-in-both events per side, the same as the headline rate. Implemented in `evidence_atlas.s1.contexts`.
- **Source checks (2026-12-22).** From the Truth Challenge V2 bioRxiv preprint (10.1101/2020.11.13.380741 v1; the Cell Genomics 2022 text was not accessible): "The HG002 V4.1 benchmark set was unblinded and available to participants for model training and methods development"; HG003/HG004 were evaluated with "the blinded HG003 and HG004 V4.2 benchmark sets"; calls were made against GRCh38. **Correction:** participants had HG002 **v4.1**, not v4.2.1. The training-sample caveat stands. Paper totals: Illumina 24, PacBio 17, ONT 3, multi-technology 20.
- **Archive integrity: ES3XW / J04SL.** In the NIST record, ES3XW ("DeepVariant Illumina (filtered for precision)") and J04SL ("DeepVariant PacBio (filtered for precision)") have **byte-identical HG002 VCFs**, while their HG003 and HG004 VCFs are distinct (no duplicates in HG003 or HG004). One HG002 file is therefore very likely misfiled. Rule: **both IDs are excluded from HG002 analyses** (`EXCLUDED_ARCHIVE_INTEGRITY`), unless VCF header provenance unambiguously shows which submission the file belongs to; that check runs on the cloud runner, not the Mac. They stay eligible for HG003/HG004. Confirmatory HG002 pool: 62 callsets. The dev pilot selection (seeded draw over the earlier deduplicated pool) is unaffected, since neither ID was drawn.
- **Technology labels.** `data/s1/technology_labels.tsv`, built by `scripts/s1/build_technology_labels.py` from the committed CC0 `data/s1/source/submission_methods.txt` (sha256 cfeb5123…). Rules: submission-name words, then unambiguous mapper evidence, else `UNRESOLVED`. Result: ILLUMINA 21, PACBIO 15, ONT 3, MULTI 12, UNRESOLVED 13 (11 have no methods row; 2 use ambiguous mappers).
- **Comparison engines for Q2/H3 (decided 2026-12-22, before freeze).** Checked on 2026-12-22 from the primary repositories. **aardvark** (PacificBiosciences/aardvark): v1.3.0, MIT licence, writes per-variant `BD` (TP/FP/FN) in labelled truth/query VCFs, needs no phasing for `compare`, and runs about 16× faster than hap.py (bioRxiv 10.1101/2025.10.03.680257). It has no official container, so the release binary is pinned by sha256. **vcfdist** (TimD1/vcfdist): latest tags are pre-releases (v2.6.4), GPL-3.0, requires phased truth and query, and splits homozygous variants into two heterozygous ones (a different event unit). **Decision:** Q2/H3 compares hap.py 0.3.15 + vcfeval 3.12.1 with **aardvark** only. vcfdist is **dropped from the confirmatory analysis**: most Truth Challenge V2 short-read submissions are unphased, and its event unit would need a separate identity rule. It may appear later only as labelled exploratory work. The 768-run plan in §5 is replaced by the matrix below.
- **Genome-wide execution design.** GitHub-hosted standard runners on a public repo are free and unlimited (docs.github.com, 2026-12-22). Limits: 20 concurrent jobs, 6 h per job, 256 jobs per matrix; public-repo ubuntu-latest has 4 vCPU, 16 GB RAM and 14 GB SSD. Artifact storage terms for public repos are not stated, so **outputs go to release assets** (each file under 2 GiB, up to 1000 assets per release, no total limit) on a tag of the form `archive/s1-confirmatory-<run>`. Matrix: one job per (sample, submission). HG002 has 62 callsets (ES3XW/J04SL excluded) × {v4.2.1, v5.0q} × {hap.py, aardvark}; HG003/HG004 have 64 each × v4.2.1 × {hap.py, aardvark}. That is about 190 jobs, one matrix. chr20 is excluded from every confirmatory output. Comparison runs per chromosome to bound memory. Estimate from the chr20 pilot: hap.py about 70 runner-hours plus aardvark; about 6–8 h wall-clock at 20 concurrent jobs. $0.
- **Prior-art rerun (2026-12-22).** The closest work is GIAB's v5.0q preprint (bioRxiv 10.64898/2026.09.23.752440). In the parts read verbatim (abstract, introduction, results, captions), it compares benchmark *content* between v4.2.1 and v5.0q (variant counts, Mbp, difficult-context ratios). It benchmarks 5 external small-variant callsets against v5.0q only. It curates discrepancies (70 per small-variant callset, stratified random, with a binomial GLM giving lower bounds of at least 82.7% benchmark-correct). In those parts it reports no same-call comparison across versions, no decomposition of metric changes and no event-level flips. Its discussion, methods and supplement were read only as a summary and must be read in full before freeze. Search engines found no other study of event-level verdict changes across truth versions (not finding one does not prove none exists). Confidence: medium. Framing implication: S1's contribution is the same-call, event-level comparison across many public callsets and the decomposition (Q5), not "v5 adds harder regions", which GIAB already reports.
- **Q2/H3 unit and metric (decided 2026-12-22, before freeze, informed by development pilot run 51144917463).**
  - Engine flips use the allele-level identity rule `s1-allele-level/0.1.0`.
  - The H3 per-submission pair is (truth-version flip rate, engine flip rate). Both are query-side, shared region, linked events, in the same allele-level unit. Truth-version uses hap.py v4.2.1 vs v5.0q; engine uses hap.py vs aardvark on v4.2.1.
  - **Sensitivity analyses (reported, not confirmatory):** excluding split het-alt keys; engine comparison on v5.0q.
  - The H3 decision rule in §3 is **unchanged**. The pilot pointed against H3 (engine flips larger). That is recorded here openly and does not alter the rule. The two-sided Wilcoxon p-value and the median paired ratio are reported as descriptive statistics.
  - Unlinked engine events (ONLY_A / ONLY_B) and unkeyable entries are reported with counts, never counted as flips.
- **ES3XW / J04SL.** Headers are identical for all three samples and carry no caller provenance (run 51144917463). Both stay excluded from HG002. The NIST note about the duplicate is optional and needs owner approval to send.
- **Q3/H4 moved to a follow-up study (decided by the owner 2026-12-22, before freeze).**
  - **Scope.** S1's confirmatory questions are Q1, Q2, Q4 and Q5 (H1, H2, H3, H5). Q3/H4 is not tested or reported in S1.
  - **Why it moved:**
    - a pre-registered model needs its features, models and thresholds fixed before freeze, which would delay S1 by weeks;
    - the pilot suggests a context-only model would largely restate H1;
    - engine disagreement (Q2) turned out to be the larger, more useful prediction target and needs its own design.
  - **Split fixed now, so S1 cannot contaminate the follow-up.** These are recorded in `config/s1/genome.json` (`follow_up_ml`), checked by code and covered by the freeze lock:
    - chromosome split: train chr1–10, validation chr11–16, test chr17, 18, 19, 21, 22 (as in §8.3);
    - 12 of the 58 non-pilot HG002 callsets (about 20%; seed 20261223) held out entirely, listed in the config.
  - **Pilot callsets are not eligible to be held out,** because they were inspected during development. Reusing the pilot seed would have re-drawn them, so the held-out draw uses a separate seed.
  - **Rules for S1:**
    - S1 reports only aggregate tables for validation/test chromosomes and held-out callsets;
    - the Q4 curation sample (§8.4) is drawn from train chromosomes (chr1–10) and non-held-out callsets only;
    - nobody inspects per-event rows of test chromosomes or held-out callsets before the follow-up protocol is frozen.
  - **Data kept for the follow-up.** The confirmatory run keeps full hap.py-vs-aardvark event rows (`engine_events.tsv.gz`) as well as the Q1 rows, so the follow-up needs no second genome-wide run. Query-VCF features such as QUAL, GQ and DP will be re-extracted from the pinned public VCFs.
- **Final prior-art check (2026-12-22, before freeze).**
  - **Source read.** I read the full text of the GIAB v5.0q preprint from its PDF: Olson et al., "The Genome In A Bottle HG002 assembly-based variant benchmark set enables comprehensive benchmarking of small and structural variants", bioRxiv 10.64898/2026.09.23.752440v1, posted 2026-10-01, 30 pages. That covers Results, Discussion, Methods, the Table 3/4 exclusions and the curation methods. The only supplement is a coverage figure (Fig. S1).
  - **What the preprint does:**
    - compares v4.2.1 and v5.0q by **content and coverage only** ("≈ 700 000 more variants in GRCh38 than in v4.2.1"; "1.5 % more of the autosomes");
    - evaluates 5 small-variant callsets against **v5.0q only**, using hap.py with vcfeval;
    - curates "70 per small variant callset" discrepancies between v5.0q and each callset ("lower confidence bound … greater than 82.7 %").
  - **What it does not do:**
    - re-score the same callsets against both versions;
    - report per-call verdict changes;
    - restrict to the shared region or decompose metric change;
    - compare engines.
  - **Q1 and Q5:** remain unreported as far as I can find (high confidence for this paper; medium overall, since not finding something is not proof of absence).
  - **Q2/H3 is not novel as a phenomenon.** Engine disagreement and its causes are documented:
    - vcfdist (Dunn & Narayanasamy, Nat Commun 2023, 10.1038/s41467-023-43876-x; Genome Biol 2024, 10.1186/s13059-024-03394-5) shows vcfeval's exact-match requirement and representation sensitivity at aggregate level;
    - aardvark (bioRxiv 10.1101/2025.10.03.680257) gives partial basepair-level credit by design;
    - the GIAB/GA4GH best-practices paper (Krusche et al. 2019) covers partial credit across comparators.

    S1's Q2 contribution is narrower and is framed that way: per-event engine flips across about 190 public callsets, set against truth-version flips in the same unit and contexts. The papers above are cited, and no novelty claim is made for engine disagreement itself.
  - **Interpretation caveat (from the preprint's Methods).** v5.0q regions exclude variants that hap.py fails to match when the benchmark is compared with itself ("a self-discrepancy step … All FPs and FNs from the self-comparison are excluded"; 15,177 bp in GRCh38). This may favour hap.py's consistency on v5.0q. The H3 primary pair therefore stays on v4.2.1, as §16 already fixes, and the v5.0q engine comparison is reported as sensitivity with this caveat.
  - **H5 prior.** The preprint's ≥82.7% lower bound concerns v5.0q-vs-callset discrepancies, not v4.2.1-vs-v5.0q flips. H5 is unchanged and is cited as context only.
  - **Training leakage.** The preprint says v5.0q drafts trained DeepVariant 1.9.0. All Truth Challenge V2 submissions date from 2020, so no S1 callset was trained on v5.0q.
  - **Versioning.** The preprint says Q100 v1.1 assembly-error corrections "will likely be included in the next benchmark version". S1 uses the md5-pinned v5.0q files; any later release is out of scope and recorded as such.
  - **Stratifications.** The preprint uses its own curation strata and recommends no stratification version. S1 keeps the five Atlas v1 GIAB v3.6 contexts.

