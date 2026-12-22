#!/usr/bin/env python3
"""S1 chr20 development pilot: hap.py against two truth versions, then verdict flips.

Runs only on a GitHub-hosted runner (it downloads ~1.5 GB of public genomic
files). For each selected Truth Challenge V2 HG002 submission it:

1. downloads the VCF and checks it against the NIST record and sidecar sha256;
2. checks the header declares chr20 with the GRCh38 length (else EXCLUDED);
3. runs pinned hap.py 0.3.15 + RTG vcfeval 3.12.1 (Atlas v1 comparator lock)
   on chr20 against GIAB v4.2.1 and v5.0q;
4. compares the two annotated VCFs event by event with the S1 verdict-flip
   tool and records wall time and output size.

Outputs are development-only (protocol draft v0.1 section 7).
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from evidence_atlas.s1 import TOOL_VERSION
from evidence_atlas.s1.contexts import context_flip_rates
from evidence_atlas.s1.engines import ENGINE_IDENTITY_RULE, engine_flip_breakdown, read_aardvark, to_allele_level
from evidence_atlas.s1.pilot import (
    PilotConfigError,
    check_digest,
    check_vcf_header,
    file_digest,
    load_config,
    parse_sidecar,
    selected_submissions,
)
from evidence_atlas.s1.verdict_flip import (
    VerdictFlipError,
    compare_runs,
    read_happy_vcf,
    read_regions,
    write_outputs,
)

STATUS_PASS = "S1_CHR20_PILOT_PASS"
LOCK_PATH = Path("environment/comparator-lock.yaml")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str) -> None:
    print(f"[{now()}] {msg}", flush=True)


def run(argv: list[str], **kw) -> subprocess.CompletedProcess:
    log("$ " + " ".join(str(a) for a in argv))
    return subprocess.run([str(a) for a in argv], check=True, text=True, **kw)


def probe(argv: list[str], match: str = "", all_lines: bool = False) -> str:
    """A tool's version line (first line, or the first containing `match`).

    Tools may print non-UTF-8 bytes, and hap.py prints a banner line first.
    """
    cp = subprocess.run([str(a) for a in argv], capture_output=True)
    text = (cp.stdout + cp.stderr).decode("utf-8", errors="replace").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if all_lines:
        return " | ".join(lines[:10])
    hits = [line for line in lines if match in line] if match else lines
    return (hits or lines or [""])[0]


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        run(["curl", "-sSfL", "--retry", "5", "--retry-delay", "10", "--retry-all-errors", "-o", dest, url])
    return dest


def read_lock() -> dict:
    import yaml  # installed by the workflow; not needed by the offline tests

    return yaml.safe_load(LOCK_PATH.read_text())


def setup_comparator(work: Path) -> tuple[list[str], dict]:
    lock = read_lock()
    image = lock["hap_py"]["container"]["reference"]
    if not image.endswith("@" + lock["hap_py"]["container"]["manifest_digest"]):
        raise PilotConfigError("hap.py image reference is not digest-pinned")
    rtg = lock["rtg_tools"]
    rtg_zip = download(rtg["linux_x64_archive_url"], work / "tools" / "rtg.zip")
    check_digest(rtg_zip, sha256=rtg["linux_x64_archive_sha256"])
    rtg_root = work / "tools"
    # unzip (not zipfile) keeps the archive's Unix execute bits, as Atlas v1 did.
    run(["unzip", "-q", "-o", rtg_zip, "-d", rtg_root])
    rtg_dir = rtg_root / f"rtg-tools-{rtg['version']}"
    if not (rtg_dir / "rtg").exists():
        raise PilotConfigError("RTG executable missing after unzip")
    run(["docker", "pull", image])
    mount = str(work.resolve())
    base = ["docker", "run", "--rm", "--volume", f"{mount}:{mount}",
            "--volume", f"{rtg_dir.resolve()}:/opt/rtg-tools-{rtg['version']}:ro", image]
    runtime = {
        "hap_py_image": image,
        "hap_py_version_output": probe(base + ["hap.py", "--version"], all_lines=True),
        "rtg_version": rtg["version"],
        "rtg_archive_sha256": rtg["linux_x64_archive_sha256"],
        "comparator_lock_sha256": file_digest(LOCK_PATH, "sha256"),
        "bcftools": probe(["bcftools", "--version"]),
        "samtools": probe(["samtools", "--version"]),
        "python": platform.python_version(),
        "verdict_flip_tool": TOOL_VERSION,
    }
    return base, runtime


def fetch_pinned(spec: dict, dest: Path, inputs: list[dict], role: str) -> Path:
    path = download(spec["url"], dest)
    observed = check_digest(path, md5=spec.get("md5"), sha256=spec.get("sha256"))
    inputs.append({"role": role, "url": spec["url"], "bytes": path.stat().st_size,
                   "pinned_md5": spec.get("md5"), **observed})
    return path


def prepare_reference(cfg: dict, work: Path, inputs: list[dict], rtg: Path) -> tuple[Path, Path]:
    ref = cfg["reference"]
    fa = fetch_pinned(ref["fasta"], work / "ref" / "GRCh38_no_alt.fasta.gz", inputs, "reference_fasta")
    fetch_pinned(ref["fai"], Path(str(fa) + ".fai"), inputs, "reference_fai")
    fetch_pinned(ref["gzi"], Path(str(fa) + ".gzi"), inputs, "reference_gzi")
    sub = work / "ref" / f"{cfg['contig']}.fa"
    with sub.open("w") as out:
        run(["samtools", "faidx", fa, cfg["contig"]], stdout=out)
    run(["samtools", "faidx", sub])
    length = int(Path(str(sub) + ".fai").read_text().split("\t")[1])
    if length != cfg["contig_length"]:
        raise PilotConfigError(f"reference {cfg['contig']} length {length} != {cfg['contig_length']}")
    sdf = work / "ref" / f"{cfg['contig']}.sdf"
    if not sdf.exists():
        run([rtg, "format", "-o", sdf, sub])
    fa.unlink()
    return sub, sdf


def prepare_truth(cfg: dict, label: str, work: Path, inputs: list[dict]) -> tuple[Path, Path]:
    spec = cfg["truths"][label]
    d = work / "truth" / label
    vcf = fetch_pinned(spec["vcf"], d / "truth.vcf.gz", inputs, f"truth_vcf:{label}")
    fetch_pinned(spec["tbi"], d / "truth.vcf.gz.tbi", inputs, f"truth_tbi:{label}")
    bed = fetch_pinned(spec["bed"], d / "truth.bed", inputs, f"truth_bed:{label}")
    contig = cfg["contig"]
    sliced = d / f"truth.{contig}.vcf.gz"
    run(["bcftools", "view", "-r", contig, "-Oz", "-o", sliced, vcf])
    run(["bcftools", "index", "--tbi", "--force", sliced])
    bed_c = d / f"truth.{contig}.bed"
    with bed.open() as src, bed_c.open("w") as out:
        for line in src:
            if line.split("\t", 1)[0] == contig:
                out.write(line)
    return sliced, bed_c


def prepare_contexts(cfg: dict, work: Path, inputs: list[dict]) -> dict:
    """Download the pinned context BEDs and keep only the pilot contig."""
    contexts = {}
    for spec in cfg["contexts"]["beds"]:
        cid = spec["context_id"]
        bed_gz = fetch_pinned(spec, work / "contexts" / f"{cid}.bed.gz", inputs, f"context_bed:{cid}")
        bed = work / "contexts" / f"{cid}.{cfg['contig']}.bed"
        with gzip.open(bed_gz, "rt") as src, bed.open("w") as out:
            for line in src:
                if line.split("\t", 1)[0] == cfg["contig"]:
                    out.write(line)
        contexts[cid] = read_regions(bed)
    return contexts


def prepare_query(cfg: dict, sub: dict, work: Path, inputs: list[dict]) -> tuple[Path | None, str]:
    d = work / "query" / sub["submission_id"]
    vcf = download(sub["url"], d / "query.vcf.gz")
    sidecar = download(sub["sha256_sidecar_url"], d / "query.vcf.gz.sha256")
    sidecar_sha = parse_sidecar(sidecar.read_text())
    if sidecar_sha != sub["sha256"]:
        raise PilotConfigError(f"{sub['submission_id']}: sidecar sha256 differs from the NIST record")
    observed = check_digest(vcf, sha256=sub["sha256"])
    inputs.append({"role": f"query_vcf:{sub['submission_id']}", "url": sub["url"],
                   "bytes": vcf.stat().st_size, **observed})
    with gzip.open(vcf, "rt", errors="replace") as handle:
        header = []
        for line in handle:
            if not line.startswith("#"):
                break
            header.append(line)
    verdict = check_vcf_header("".join(header), cfg["contig"], cfg["contig_length"])
    if not verdict.eligible:
        return None, verdict.reason
    ready = vcf
    if subprocess.run(["bcftools", "index", "--tbi", "--force", vcf]).returncode != 0:
        ready = d / "query.sorted.vcf.gz"
        run(["bcftools", "sort", "-Oz", "-o", ready, vcf])
        run(["bcftools", "index", "--tbi", "--force", ready])
    sliced = d / f"query.{cfg['contig']}.vcf.gz"
    run(["bcftools", "view", "-r", cfg["contig"], "-Oz", "-o", sliced, ready])
    run(["bcftools", "index", "--tbi", "--force", sliced])
    vcf.unlink()
    return sliced, "ELIGIBLE"


def happy(base: list[str], truth: Path, query: Path, bed: Path, ref: Path, sdf: Path,
          prefix: Path, rtg_version: str, logs: Path) -> dict:
    prefix.parent.mkdir(parents=True, exist_ok=True)
    argv = base + ["hap.py", truth.resolve(), query.resolve(), "-f", bed.resolve(), "-r", ref.resolve(),
                   "-o", prefix.resolve(), "-V", "--engine=vcfeval",
                   f"--engine-vcfeval-path=/opt/rtg-tools-{rtg_version}/rtg",
                   "--engine-vcfeval-template", sdf.resolve(), "--threads=2"]
    t0 = time.monotonic()
    with (logs / f"{prefix.name}.stdout.log").open("w") as out, (logs / f"{prefix.name}.stderr.log").open("w") as err:
        run(argv, stdout=out, stderr=err)
    return {"argv": [str(a) for a in argv], "wall_seconds": round(time.monotonic() - t0, 1)}


def setup_aardvark(cfg: dict, work: Path, inputs: list[dict]) -> tuple[Path, dict]:
    """Download the sha256-pinned aardvark release binary and extract it."""
    import tarfile

    spec = cfg["engines"]["aardvark"]
    tgz = fetch_pinned(spec, work / "tools" / "aardvark.tar.gz", inputs, "engine:aardvark")
    dest = work / "tools" / "aardvark"
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tgz) as tar:
        tar.extractall(dest, filter="data")
    exe = next(p for p in dest.rglob("aardvark") if p.is_file())
    exe.chmod(0o755)
    return exe, {"aardvark_version_output": probe([exe, "--version"], all_lines=True),
                 "aardvark_pin": spec["version"], "aardvark_sha256": spec["sha256"]}


def aardvark(exe: Path, spec: dict, truth: Path, query: Path, bed: Path, ref: Path, out_dir: Path,
             logs: Path, name: str) -> dict:
    argv = [exe, *spec["args"], "--reference", ref, "--truth-vcf", truth, "--query-vcf", query,
            "--regions", bed, "--output-dir", out_dir]
    t0 = time.monotonic()
    with (logs / f"{name}.stdout.log").open("w") as o, (logs / f"{name}.stderr.log").open("w") as e:
        run(argv, stdout=o, stderr=e)
    return {"argv": [str(a) for a in argv], "wall_seconds": round(time.monotonic() - t0, 1)}


def happy_totals(summary_csv: Path) -> dict[str, int]:
    """hap.py's own TRUTH.TP / TRUTH.FN / QUERY.FP, SNP + INDEL, Filter=ALL.

    summary.csv has no QUERY.TP column, so query TPs are not reconciled.
    """
    import csv

    totals = {"TRUTH:TP": 0, "TRUTH:FN": 0, "QUERY:FP": 0}
    with summary_csv.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("Filter") != "ALL":
                continue
            totals["TRUTH:TP"] += int(row["TRUTH.TP"])
            totals["TRUTH:FN"] += int(row["TRUTH.FN"])
            totals["QUERY:FP"] += int(row["QUERY.FP"])
    return totals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=Path("config/s1/chr20_pilot.json"))
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        print("REFUSED: the S1 pilot downloads genomic data and runs only on a GitHub-hosted runner.", file=sys.stderr)
        return 2

    cfg = load_config(args.config)
    work, out = args.work_dir, args.out_dir
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    inputs: list[dict] = []
    started = now()
    t_start = time.monotonic()

    try:
        return _pipeline(args, cfg, work, out, logs, inputs, started, t_start)
    except Exception as exc:
        (out / "pilot_summary.json").write_text(json.dumps({
            "status": "S1_CHR20_PILOT_FAILED",
            "error": f"{type(exc).__name__}: {exc}",
            "inputs": inputs,
            "started_at": started,
            "failed_at": now(),
        }, indent=2, sort_keys=True) + "\n")
        raise


def compare_engines(cfg, exe, sid, truths, query, ref, work, out, logs, happy_runs, contexts) -> dict:
    """Q2 (hap.py vs aardvark per truth) and aardvark's own truth-version comparison."""
    spec = cfg["engines"]["aardvark"]
    a, b = cfg["comparison"]["a"], cfg["comparison"]["b"]
    av_runs, result = {}, {"status": "COMPARED", "aardvark": {}, "happy_vs_aardvark": {}}
    for label, (tvcf, tbed) in truths.items():
        od = work / "aardvark" / sid / label
        result["aardvark"][label] = aardvark(exe, spec, tvcf, query, tbed, ref, od, logs, f"{sid}.{label}.aardvark")
        summary_tsv = od / "summary.tsv"
        if summary_tsv.exists():
            shutil.copy2(summary_tsv, out / sid / f"aardvark_summary.{label}.tsv")
        av_runs[label] = read_aardvark(od / "truth.vcf.gz", od / "query.vcf.gz", f"aardvark:{label}", cfg["assembly"])
        hp_allele, expanded = to_allele_level(happy_runs[label])
        regions = read_regions(tbed)
        rows, summ = compare_runs(hp_allele, av_runs[label], regions, regions)
        result["happy_vs_aardvark"][label] = {
            "flip_rate": summ["shared_region_flip_rate"],
            "flip_directions": summ["shared_region_flip_directions"],
            "breakdown": engine_flip_breakdown(rows, expanded),
            "link_counts": {k: v for k, v in _link_counts(rows).items()},
            "unresolved_reasons": summ["unresolved_reasons"],
            "contexts": context_flip_rates(rows, contexts)["rates"],
        }
    # H3 compares engine flips with truth-version flips in the same allele-level unit.
    (hp_a, exp_a), (hp_b, exp_b) = to_allele_level(happy_runs[a]), to_allele_level(happy_runs[b])
    rows, summ = compare_runs(hp_a, hp_b, read_regions(truths[a][1]), read_regions(truths[b][1]))
    result["happy_truth_version_allele_level"] = {
        "flip_rate": summ["shared_region_flip_rate"],
        "breakdown": engine_flip_breakdown(rows, exp_a | exp_b),
    }
    rows, summ = compare_runs(av_runs[a], av_runs[b], read_regions(truths[a][1]), read_regions(truths[b][1]))
    result["aardvark_truth_version"] = {
        "flip_rate": summ["shared_region_flip_rate"],
        "attribution": summ["attribution"],
        "contexts": context_flip_rates(rows, contexts)["rates"],
    }
    shutil.rmtree(work / "aardvark" / sid, ignore_errors=True)
    return result


def _link_counts(rows) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in rows:
        k = f"{r['side']}:{r['region_class']}:{r['link_state']}"
        counts[k] = counts.get(k, 0) + 1
    return dict(sorted(counts.items()))


def _pipeline(args, cfg, work, out, logs, inputs, started, t_start) -> int:
    base, runtime = setup_comparator(work)
    rtg_exe = work / "tools" / f"rtg-tools-{runtime['rtg_version']}" / "rtg"
    ref, sdf = prepare_reference(cfg, work, inputs, rtg_exe)
    truths = {label: prepare_truth(cfg, label, work, inputs) for label in cfg["comparison"]["order"]}
    contexts = prepare_contexts(cfg, work, inputs)
    aardvark_exe, aardvark_runtime = setup_aardvark(cfg, work, inputs)
    runtime.update(aardvark_runtime)
    runtime["engine_identity_rule"] = ENGINE_IDENTITY_RULE

    submissions = []
    for sub in selected_submissions(cfg):
        sid = sub["submission_id"]
        record = {"submission_id": sid, "status": None, "happy": {}}
        query, reason = prepare_query(cfg, sub, work, inputs)
        if query is None:
            record["status"] = reason
            submissions.append(record)
            log(f"{sid}: {reason}")
            continue
        prefixes = {}
        for label, (tvcf, tbed) in truths.items():
            prefix = work / "happy" / sid / f"{sid}.{label}"
            record["happy"][label] = happy(base, tvcf, query, tbed, ref, sdf, prefix, runtime["rtg_version"], logs)
            prefixes[label] = prefix
            summary_csv = Path(str(prefix) + ".summary.csv")
            if summary_csv.exists():
                dest = out / sid / f"happy_summary.{label}.csv"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(summary_csv, dest)
        a, b = cfg["comparison"]["a"], cfg["comparison"]["b"]
        try:
            run_a = read_happy_vcf(Path(str(prefixes[a]) + ".vcf.gz"), a, cfg["assembly"])
            run_b = read_happy_vcf(Path(str(prefixes[b]) + ".vcf.gz"), b, cfg["assembly"])
            rows, summary = compare_runs(run_a, run_b, read_regions(truths[a][1]), read_regions(truths[b][1]))
        except VerdictFlipError as exc:
            record["status"] = f"FAILED_COMPARISON: {exc}"
            submissions.append(record)
            continue
        summary["contexts"] = context_flip_rates(rows, contexts)
        record["outputs_sha256"] = write_outputs(rows, summary, out / sid)
        record["context_flip_rates"] = summary["contexts"]["rates"]
        events = out / sid / "events.tsv"
        with events.open("rb") as src, gzip.open(str(events) + ".gz", "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst)
        events.unlink()
        record["status"] = "COMPARED"
        record["event_rows"] = len(rows)
        record["shared_region_flip_rate"] = summary["shared_region_flip_rate"]
        shared_unresolved: dict[str, int] = {}
        for e in summary["unresolved_reasons"]:
            if e["region_class"] == "SHARED":
                k = f"{e['side']}:{e['run']}:{e['reason']}"
                shared_unresolved[k] = shared_unresolved.get(k, 0) + e["n"]
        record["shared_region_unresolved"] = dict(sorted(shared_unresolved.items()))
        record["attribution"] = summary["attribution"]
        # Our counts are per record-side; hap.py counts per variant after its own
        # decomposition, so small differences are expected. Reported, not asserted.
        recon = {}
        for run_label, truth_label in (("A", a), ("B", b)):
            csv_path = out / sid / f"happy_summary.{truth_label}.csv"
            ours = {k: sum(v.values()) for k, v in summary["attribution"][run_label].items()}
            recon[truth_label] = {
                "happy": happy_totals(csv_path) if csv_path.exists() else None,
                "verdict_flip": {k: ours.get(k, 0) for k in ("TRUTH:TP", "TRUTH:FN", "QUERY:FP")},
            }
        record["reconciliation"] = recon
        try:
            record["engines"] = compare_engines(cfg, aardvark_exe, sid, truths, query, ref, work, out,
                                                logs, {a: run_a, b: run_b}, contexts)
        except Exception as exc:  # an engine failure is recorded, not fatal for the submission
            record["engines"] = {"status": f"FAILED: {type(exc).__name__}: {exc}"}
        submissions.append(record)
        shutil.rmtree(work / "happy" / sid, ignore_errors=True)

    pilot = {
        "status": STATUS_PASS,
        "stage": cfg["stage"],
        "statement": cfg["statement"],
        "config_sha256": file_digest(args.config, "sha256"),
        "selection": cfg["selection"],
        "comparison": cfg["comparison"],
        "runtime": runtime,
        "inputs": inputs,
        "submissions": submissions,
        "github": {k: os.environ.get(k) for k in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")},
        "started_at": started,
        "finished_at": now(),
        "wall_seconds": round(time.monotonic() - t_start, 1),
    }
    (out / "pilot_summary.json").write_text(json.dumps(pilot, indent=2, sort_keys=True) + "\n")
    compared = sum(1 for s in submissions if s["status"] == "COMPARED")
    log(f"compared {compared}/{len(submissions)} submissions")
    if compared == 0:
        print("S1_CHR20_PILOT_FAILED: no submission compared", file=sys.stderr)
        return 1
    print(STATUS_PASS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
