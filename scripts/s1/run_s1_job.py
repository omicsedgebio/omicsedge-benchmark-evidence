#!/usr/bin/env python3
"""One S1 genome-wide job: one (sample, submission), one chromosome at a time.

Runs only on a GitHub-hosted runner. Mode ``dry-run`` uses chr20 only (the
development chromosome); ``confirmatory`` is refused until the config is
frozen and fully pinned (``evidence_atlas.s1.genome``).

Per chromosome it runs hap.py (+vcfeval) and aardvark against each truth of
the sample, compares the outputs, keeps per-chromosome summaries, and deletes
the intermediate files. Summaries are merged by adding counts
(``evidence_atlas.s1.merge``). Outputs:

- ``job_summary.json``: inputs, runtime, per-chromosome and merged summaries;
- ``q1_events.tsv.gz``: every hap.py v4.2.1-vs-v5.0q event row (HG002 only);
- ``engine_events.tsv.gz``: every hap.py-vs-aardvark event row, with a comparison
  column (kept for the follow-up ML study's secondary label);
- ``flips.tsv.gz``: the flip rows of every comparison, with a comparison column.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_chr20_pilot as rp  # noqa: E402  (shared, tested pilot helpers)

from evidence_atlas.s1 import TOOL_VERSION  # noqa: E402
from evidence_atlas.s1.contexts import context_flip_rates  # noqa: E402
from evidence_atlas.s1.contig_names import bare_to_chr_map  # noqa: E402
from evidence_atlas.s1.engines import (  # noqa: E402
    ENGINE_IDENTITY_RULE,
    engine_flip_breakdown,
    read_aardvark,
    to_allele_level,
)
from evidence_atlas.s1.gate import happy_counts  # noqa: E402
from evidence_atlas.s1.genome import job_contigs, validate_genome_config  # noqa: E402
from evidence_atlas.s1.merge import merge_summaries  # noqa: E402
from evidence_atlas.s1.pilot import check_vcf_header, parse_sidecar  # noqa: E402
from evidence_atlas.s1.verdict_flip import (  # noqa: E402
    FLIP,
    OUTPUT_COLUMNS,
    compare_runs,
    read_happy_vcf,
    read_regions,
)

STATUS_PASS = "S1_JOB_PASS"
STATUS_EXCLUDED = "S1_JOB_EXCLUDED_ALL_CONTIGS"
log = rp.log
run = rp.run


def split_bed(src: Path, dest_dir: Path, contigs: list[str], gz: bool) -> dict[str, Path]:
    """Split a BED into one file per wanted contig in a single pass."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    paths = {c: dest_dir / f"{c}.bed" for c in contigs}
    handles = {c: p.open("w") for c, p in paths.items()}
    opener = gzip.open if gz else open
    try:
        with opener(src, "rt") as fh:
            for line in fh:
                h = handles.get(line.split("\t", 1)[0])
                if h:
                    h.write(line)
    finally:
        for h in handles.values():
            h.close()
    return paths


def read_header(vcf: Path) -> str:
    header = []
    with gzip.open(vcf, "rt", errors="replace") as handle:
        for line in handle:
            if not line.startswith("#"):
                break
            header.append(line)
    return "".join(header)


def fetch_query(sub: dict, work: Path, inputs: list[dict], contigs: list[str]) -> tuple[Path, str]:
    d = work / "query"
    vcf = rp.download(sub["url"], d / "query.vcf.gz")
    sidecar = rp.download(sub["sha256_sidecar_url"], d / "query.vcf.gz.sha256")
    if parse_sidecar(sidecar.read_text()) != sub["sha256"]:
        raise rp.PilotConfigError(f"{sub['submission_id']}: sidecar sha256 differs from the NIST record")
    observed = rp.check_digest(vcf, sha256=sub["sha256"])
    inputs.append({"role": f"query_vcf:{sub['submission_id']}", "url": sub["url"],
                   "bytes": vcf.stat().st_size, **observed})
    header = read_header(vcf)
    mapping = bare_to_chr_map(header, contigs)
    if mapping:  # deviation D2: bare GRCh38 names renamed; the length check still applies
        mfile = d / "rename_chrs.txt"
        mfile.write_text("".join(f"{k}\t{v}\n" for k, v in mapping.items()))
        renamed = d / "query.renamed.vcf.gz"
        run(["bcftools", "annotate", "--rename-chrs", mfile, "-Oz", "-o", renamed, vcf])
        vcf.unlink()
        vcf = renamed
        header = read_header(vcf)
        inputs[-1]["contig_names_renamed"] = sorted(mapping)
    ready = vcf
    if rp.subprocess.run(["bcftools", "index", "--tbi", "--force", vcf]).returncode != 0:
        ready = d / "query.sorted.vcf.gz"
        run(["bcftools", "sort", "-Oz", "-o", ready, vcf])
        run(["bcftools", "index", "--tbi", "--force", ready])
        vcf.unlink()
    return ready, header


# Deviation D6: records whose REF has any base other than A/C/G/T (IUPAC codes, N) are removed
# from truth and query before comparison, and counted. vcfeval aborts when two files disagree on
# such a REF (seen at chr1:248755122, R != N).
# Deviation D9: records with an ALT allele identical to REF (invalid VCF; vcfeval aborts on them,
# seen at chr6:28719765 C/C in HG002 CZA1Y) are removed and counted the same way.
# Both rules are applied in Python on the text records (D9 replaces D6's bcftools expression, which
# printed one debug line per record); a record is counted once, under the first rule it breaks.
_ACGT = set("ACGTacgt")


def record_problem(line: str) -> str | None:
    """'non_acgt_ref', 'alt_equals_ref' or None for one VCF data line."""
    cols = line.split("\t", 5)
    ref = cols[3]
    if not ref or any(c not in _ACGT for c in ref):
        return "non_acgt_ref"
    if any(alt.upper() == ref.upper() for alt in cols[4].split(",")):
        return "alt_equals_ref"
    return None


def slice_vcf(src: Path, contig: str, dest: Path) -> tuple[Path, int, int]:
    """One contig of ``src`` without D6/D9 records; returns (dest, non-ACGT REF, ALT == REF)."""
    log(f"$ bcftools view -r {contig} {src} | D6/D9 record filter | bcftools view -Oz -o {dest}")
    counts = {"non_acgt_ref": 0, "alt_equals_ref": 0}
    # surrogateescape: any non-UTF-8 byte passes through unchanged
    text = {"encoding": "utf-8", "errors": "surrogateescape"}
    reader = rp.subprocess.Popen(["bcftools", "view", "-r", contig, str(src)], stdout=rp.subprocess.PIPE, **text)
    writer = rp.subprocess.Popen(["bcftools", "view", "-Oz", "-o", str(dest), "-"], stdin=rp.subprocess.PIPE,
                                 **text)
    for line in reader.stdout:
        if not line.startswith("#"):
            problem = record_problem(line)
            if problem:
                counts[problem] += 1
                continue
        writer.stdin.write(line)
    writer.stdin.close()
    if reader.wait() != 0 or writer.wait() != 0:
        raise rp.subprocess.CalledProcessError(reader.returncode or writer.returncode, "bcftools view (slice)")
    run(["bcftools", "index", "--tbi", "--force", dest])
    return dest, counts["non_acgt_ref"], counts["alt_equals_ref"]


def selftest_ref_filter(work: Path) -> dict:
    """Prove on this runner that the D6/D9 filter keeps valid records and removes the others."""
    d = work / "selftest"
    d.mkdir(parents=True, exist_ok=True)
    text = ("##fileformat=VCFv4.2\n##contig=<ID=chr1,length=1000>\n"
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
            "chr1\t10\t.\tA\tG\t.\tPASS\t.\nchr1\t20\t.\tR\tA\t.\tPASS\t.\n"
            "chr1\t30\t.\tN\tA\t.\tPASS\t.\nchr1\t40\t.\tACGT\tA\t.\tPASS\t.\n"
            "chr1\t50\t.\tC\tC\t.\tPASS\t.\nchr1\t60\t.\tC\tT,c\t.\tPASS\t.\n"
            "chr1\t70\t.\tC\tCT,<DEL>\t.\tPASS\t.\n")
    (d / "t.vcf").write_text(text)
    run(["bcftools", "view", "-Oz", "-o", d / "t.vcf.gz", d / "t.vcf"])
    run(["bcftools", "index", "--tbi", "--force", d / "t.vcf.gz"])
    out, non_acgt, alt_eq = slice_vcf(d / "t.vcf.gz", "chr1", d / "out.vcf.gz")
    kept = rp.subprocess.run(["bcftools", "view", "-H", str(out)], check=True, capture_output=True,
                             text=True).stdout.split("\n")
    kept_pos = [line.split("\t")[1] for line in kept if line.strip()]
    if non_acgt != 2 or alt_eq != 2 or kept_pos != ["10", "40", "70"]:
        raise rp.PilotConfigError(f"record filter self-test failed: non_acgt={non_acgt}, alt_eq={alt_eq}, "
                                  f"kept={kept_pos}")
    return {"removed": non_acgt + alt_eq, "non_acgt_ref_removed": non_acgt, "alt_equals_ref_removed": alt_eq,
            "kept_positions": kept_pos}


class RowSink:
    """Streams event rows to a gzipped TSV so no chromosome's rows are kept."""

    def __init__(self, path: Path, extra: tuple[str, ...] = ()):
        self.extra = extra
        self.handle = gzip.open(path, "wt", compresslevel=6, newline="\n")
        self.handle.write("\t".join(extra + OUTPUT_COLUMNS) + "\n")
        self.n = 0

    def write(self, rows, **extra_values) -> None:
        prefix = [str(extra_values[k]) for k in self.extra]
        for r in rows:
            self.handle.write("\t".join(prefix + [str(r[c]) for c in OUTPUT_COLUMNS]) + "\n")
            self.n += 1

    def close(self) -> None:
        self.handle.close()


def link_counts(rows) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in rows:
        k = f"{r['side']}:{r['region_class']}:{r['link_state']}"
        counts[k] = counts.get(k, 0) + 1
    return counts


def summarize_comparison(rows, summary, contexts, expanded=None) -> dict:
    summary.pop("inputs", None)  # per-chromosome file paths; the job record lists the real inputs
    summary["contexts"] = context_flip_rates(rows, contexts)
    summary["link_counts"] = link_counts(rows)
    if expanded is not None:
        summary["engine_breakdown"] = engine_flip_breakdown(rows, expanded)
    return summary


STATUS_ENGINE_ERROR = "EXCLUDED_ENGINE_ERROR"


def engine_error(contig, engine, truth, stderr_log: Path, non_acgt, alt_eq, cdir) -> dict:
    """Deviation D9: an engine that exits non-zero on one chromosome excludes that chromosome for
    this callset (mechanical, reported with the error line) instead of failing the whole job. No
    rows of the chromosome have been written yet: engines all run before any comparison."""
    lines = []
    if stderr_log.exists():
        lines = [ln.strip() for ln in stderr_log.read_text(errors="replace").splitlines() if ln.strip()]
    # hap.py prefixes every log line (traceback included) with ERROR, so prefer the message line
    messages = [ln for ln in lines if "Error:" in ln or "Exception:" in ln or "error:" in ln]
    errors = [ln for ln in lines if "error" in ln.lower()]
    line = (messages[:1] or errors[-1:] or lines[-1:] or ["(no stderr)"])[0][:500]
    log(f"{contig}: {engine} ({truth}) failed; chromosome excluded: {line}")
    shutil.rmtree(cdir, ignore_errors=True)
    return {"status": STATUS_ENGINE_ERROR, "engine": engine, "truth": truth, "error": line,
            "non_acgt_ref_removed": non_acgt, "alt_equals_ref_removed": alt_eq}


def job_status(compared: list[str], excluded: dict[str, str]) -> str:
    """PASS if any chromosome was compared. With none compared, an engine error on any chromosome
    makes the job a mechanical failure (section 10), so D9 cannot hide a broken engine; otherwise
    it is an eligibility exclusion (D3)."""
    if compared:
        return STATUS_PASS
    if STATUS_ENGINE_ERROR in excluded.values():
        return f"FAILED: {STATUS_ENGINE_ERROR} on every compared chromosome"
    return STATUS_EXCLUDED


def run_contig(cfg, sample_cfg, contig, length, tools, files, ctx_beds, query_full, query_header,
               work, logs, sid, q1_sink, flip_sink, engine_sink) -> dict:
    verdict = check_vcf_header(query_header, contig, length)
    if not verdict.eligible:
        return {"status": verdict.reason}
    cdir = work / "contig" / contig
    cdir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    ref = cdir / f"{contig}.fa"
    with ref.open("w") as out:
        run(["samtools", "faidx", files["fasta"], contig], stdout=out)
    run(["samtools", "faidx", ref])
    sdf = cdir / f"{contig}.sdf"
    run([tools["rtg_exe"], "format", "-o", sdf, ref])
    query, removed_q, alt_eq_q = slice_vcf(query_full, contig, cdir / "query.vcf.gz")
    non_acgt = {"query": removed_q}
    alt_eq = {"query": alt_eq_q}
    contexts = {cid: read_regions(p[contig]) for cid, p in ctx_beds.items()}

    happy_runs, av_runs, regions, record = {}, {}, {}, {"status": "COMPARED", "happy": {}, "aardvark": {}}
    for label in sample_cfg["truths"]:
        tvcf, removed_t, alt_eq_t = slice_vcf(files[f"truth_vcf:{label}"], contig,
                                              cdir / f"truth.{label}.vcf.gz")
        non_acgt[f"truth:{label}"] = removed_t
        alt_eq[f"truth:{label}"] = alt_eq_t
        tbed = files[f"truth_bed_split:{label}"][contig]
        regions[label] = read_regions(tbed)
        prefix = cdir / "happy" / f"{sid}.{label}.{contig}"
        try:
            record["happy"][label] = rp.happy(tools["happy_base"], tvcf, query, tbed, ref, sdf, prefix,
                                              tools["rtg_version"], logs)
        except rp.subprocess.CalledProcessError:
            return engine_error(contig, "hap.py", label, logs / f"{prefix.name}.stderr.log", non_acgt, alt_eq,
                                cdir)
        summary_csv = Path(str(prefix) + ".summary.csv")
        record["happy"][label]["totals"] = rp.happy_totals(summary_csv) if summary_csv.exists() else None
        record["happy"][label]["counts"] = happy_counts(summary_csv) if summary_csv.exists() else None
        happy_runs[label] = read_happy_vcf(Path(str(prefix) + ".vcf.gz"), f"happy:{label}", cfg["assembly"])
        od = cdir / "aardvark" / label
        av_name = f"{sid}.{label}.{contig}.aardvark"
        try:
            record["aardvark"][label] = rp.aardvark(tools["aardvark_exe"], cfg["engines"]["aardvark"], tvcf,
                                                    query, tbed, ref, od, logs, av_name)
        except rp.subprocess.CalledProcessError:
            return engine_error(contig, "aardvark", label, logs / f"{av_name}.stderr.log", non_acgt, alt_eq,
                                cdir)
        av_runs[label] = read_aardvark(od / "truth.vcf.gz", od / "query.vcf.gz", f"aardvark:{label}",
                                       cfg["assembly"])

    comps: dict[str, dict] = {}
    for label in sample_cfg["truths"]:
        hp, expanded = to_allele_level(happy_runs[label])
        rows, summ = compare_runs(hp, av_runs[label], regions[label], regions[label])
        comps[f"engine:{label}"] = summarize_comparison(rows, summ, contexts, expanded)
        engine_sink.write(rows, comparison=f"engine:{label}")
        flip_sink.write((r for r in rows if r["status"] == FLIP), comparison=f"engine:{label}")
    comp = sample_cfg["comparison"]
    if comp is not None:
        a, b = comp["a"], comp["b"]
        rows, summ = compare_runs(happy_runs[a], happy_runs[b], regions[a], regions[b])
        comps["truth:happy"] = summarize_comparison(rows, summ, contexts)
        q1_sink.write(rows)
        flip_sink.write((r for r in rows if r["status"] == FLIP), comparison="truth:happy")
        (ha, ea), (hb, eb) = to_allele_level(happy_runs[a]), to_allele_level(happy_runs[b])
        rows, summ = compare_runs(ha, hb, regions[a], regions[b])
        comps["truth:happy_allele_level"] = summarize_comparison(rows, summ, contexts, ea | eb)
        rows, summ = compare_runs(av_runs[a], av_runs[b], regions[a], regions[b])
        comps["truth:aardvark"] = summarize_comparison(rows, summ, contexts)
        flip_sink.write((r for r in rows if r["status"] == FLIP), comparison="truth:aardvark")
    record["comparisons"] = comps
    record["non_acgt_ref_removed"] = non_acgt
    record["alt_equals_ref_removed"] = alt_eq
    record["wall_seconds"] = round(time.monotonic() - t0, 1)
    shutil.rmtree(cdir, ignore_errors=True)
    return record


def _job(args, cfg, work, out, logs, inputs) -> dict:
    sample_cfg = cfg["samples"][args.sample]
    sub = next(s for s in sample_cfg["submissions"] if s["submission_id"] == args.submission)
    contigs = job_contigs(cfg, args.mode)

    happy_base, runtime = rp.setup_comparator(work)
    aardvark_exe, av_runtime = rp.setup_aardvark(cfg, work, inputs)
    runtime.update(av_runtime)
    runtime["engine_identity_rule"] = ENGINE_IDENTITY_RULE
    runtime["ref_filter_selftest"] = selftest_ref_filter(work)
    tools = {"happy_base": happy_base, "rtg_version": runtime["rtg_version"], "aardvark_exe": aardvark_exe,
             "rtg_exe": work / "tools" / f"rtg-tools-{runtime['rtg_version']}" / "rtg"}

    ref = cfg["reference"]
    fasta = rp.fetch_pinned(ref["fasta"], work / "ref" / "GRCh38_no_alt.fasta.gz", inputs, "reference_fasta")
    fai = rp.fetch_pinned(ref["fai"], Path(str(fasta) + ".fai"), inputs, "reference_fai")
    rp.fetch_pinned(ref["gzi"], Path(str(fasta) + ".gzi"), inputs, "reference_gzi")
    lengths = {line.split("\t")[0]: int(line.split("\t")[1]) for line in fai.read_text().splitlines()}
    files = {"fasta": fasta}
    for label, spec in sample_cfg["truths"].items():
        d = work / "truth" / label
        files[f"truth_vcf:{label}"] = rp.fetch_pinned(spec["vcf"], d / "truth.vcf.gz", inputs,
                                                      f"truth_vcf:{args.sample}:{label}")
        rp.fetch_pinned(spec["tbi"], d / "truth.vcf.gz.tbi", inputs, f"truth_tbi:{args.sample}:{label}")
        bed = rp.fetch_pinned(spec["bed"], d / "truth.bed", inputs, f"truth_bed:{args.sample}:{label}")
        files[f"truth_bed_split:{label}"] = split_bed(bed, d / "split", contigs, gz=False)
    ctx_beds = {}
    for spec in cfg["contexts"]["beds"]:
        cid = spec["context_id"]
        bed_gz = rp.fetch_pinned(spec, work / "contexts" / f"{cid}.bed.gz", inputs, f"context_bed:{cid}")
        ctx_beds[cid] = split_bed(bed_gz, work / "contexts" / cid, contigs, gz=True)
        bed_gz.unlink()
    query_full, query_header = fetch_query(sub, work, inputs, contigs)

    q1_sink = RowSink(out / "q1_events.tsv.gz") if sample_cfg["comparison"] else None
    flip_sink = RowSink(out / "flips.tsv.gz", extra=("comparison",))
    engine_sink = RowSink(out / "engine_events.tsv.gz", extra=("comparison",))
    per_contig = {}
    try:
        for contig in contigs:
            log(f"{args.sample}/{args.submission}: {contig}")
            per_contig[contig] = run_contig(cfg, sample_cfg, contig, lengths[contig], tools, files, ctx_beds,
                                            query_full, query_header, work, logs, args.submission,
                                            q1_sink or _NullSink(), flip_sink, engine_sink)
    finally:
        flip_sink.close()
        engine_sink.close()
        if q1_sink:
            q1_sink.close()

    compared = [c for c in per_contig.values() if c["status"] == "COMPARED"]
    names = sorted({k for c in compared for k in c["comparisons"]})
    merged = {k: merge_summaries([c["comparisons"][k] for c in compared if k in c["comparisons"]])
              for k in names}
    happy_merged = {}
    for label in sample_cfg["truths"]:
        parts = [c["happy"][label]["counts"] for c in compared if c["happy"][label].get("counts")]
        happy_merged[label] = merge_summaries(parts) if parts else None
    return {"runtime": runtime, "per_contig": per_contig, "merged": merged, "happy_counts": happy_merged,
            "contigs_compared": [k for k, c in per_contig.items() if c["status"] == "COMPARED"],
            "contigs_excluded": {k: c["status"] for k, c in per_contig.items() if c["status"] != "COMPARED"},
            "rows_written": {"q1_events": q1_sink.n if q1_sink else 0, "flips": flip_sink.n,
                             "engine_events": engine_sink.n}}


class _NullSink:
    def write(self, rows, **_kw) -> None:
        for _ in rows:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config/s1/genome.json"))
    parser.add_argument("--mode", choices=("dry-run", "confirmatory"), required=True)
    parser.add_argument("--sample", required=True)
    parser.add_argument("--submission", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        print("REFUSED: S1 genome jobs run only on a GitHub-hosted runner.", file=sys.stderr)
        return 2
    cfg = json.loads(args.config.read_text())
    validate_genome_config(cfg, args.mode)
    if args.mode == "confirmatory":
        import freeze_s1_protocol

        problems = freeze_s1_protocol.check()
        if problems:
            print("REFUSED: S1 protocol lock does not verify: " + "; ".join(problems[:5]), file=sys.stderr)
            return 3
    out = args.out_dir
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    work = args.work_dir
    work.mkdir(parents=True, exist_ok=True)
    inputs: list[dict] = []
    started, t0 = rp.now(), time.monotonic()
    record = {"status": None, "mode": args.mode, "sample": args.sample, "submission_id": args.submission,
              "tool_version": TOOL_VERSION, "config_sha256": rp.file_digest(args.config, "sha256"),
              "git_sha": os.environ.get("GITHUB_SHA"), "run_id": os.environ.get("GITHUB_RUN_ID"),
              "started": started, "inputs": inputs,
              "statement": "Development-only output (chr20)." if args.mode == "dry-run"
              else "Confirmatory output under the frozen S1 protocol."}
    try:
        record.update(_job(args, cfg, work, out, logs, inputs))
        # An eligible job compares at least one chromosome; otherwise it is an exclusion, shown as such.
        record["status"] = job_status(record["contigs_compared"], record["contigs_excluded"])
    except Exception as exc:  # recorded so a failed job still leaves evidence
        record["status"] = f"FAILED: {type(exc).__name__}: {exc}"
        record["traceback"] = traceback.format_exc()[-4000:]
    record["finished"] = rp.now()
    record["wall_seconds"] = round(time.monotonic() - t0, 1)
    (out / "job_summary.json").write_text(json.dumps(record, indent=2, sort_keys=True, default=str) + "\n")
    log(record["status"])
    return 0 if record["status"] in (STATUS_PASS, STATUS_EXCLUDED) else 1


if __name__ == "__main__":
    raise SystemExit(main())
