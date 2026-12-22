#!/usr/bin/env python3
"""Freeze, or verify, the S1 protocol before any confirmatory output exists.

Writes ``docs/s1/s1_protocol.lock`` in the repository's ``.lock`` convention
(``key=value`` rows; ``<path>_sha256=`` digests; a ``status=`` row) over:

* S1 protocol and method documents (``docs/s1/*.md``);
* S1 configs and source snapshots (``config/s1``, ``data/s1``);
* S1 code (``src/evidence_atlas/s1``, ``scripts/s1``) and workflows;
* the comparator lock (hap.py image digest, RTG archive digest).

``--write`` is the freeze itself and needs the owner's approval. It is
refused unless ``config/s1/genome.json`` already says ``stage: frozen``.
``--check`` is run by every confirmatory job before it starts.

Usage (from the repository root):

    python scripts/s1/freeze_s1_protocol.py --check
    python scripts/s1/freeze_s1_protocol.py --write --approved-by "<name>" --date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCK = Path("docs/s1/s1_protocol.lock")
GENOME_CONFIG = Path("config/s1/genome.json")
LOCKED_GLOBS = (
    "docs/s1/*.md",
    "config/s1/*.json",
    "data/s1/**/*",
    "src/evidence_atlas/s1/*.py",
    "scripts/s1/*.py",
    ".github/workflows/s1_*.yml",
    "environment/comparator-lock.yaml",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def locked_paths(root: Path = REPO_ROOT) -> list[str]:
    out: set[str] = set()
    for pattern in LOCKED_GLOBS:
        for p in root.glob(pattern):
            if p.is_file() and "__pycache__" not in p.parts:
                out.add(p.relative_to(root).as_posix())
    return sorted(out)


def render(root: Path, approved_by: str, date: str, revision: str = "v1.0") -> str:
    lines = ["study=S1 benchmark verdict stability", "status=FROZEN_S1_PROTOCOL",
             f"revision={revision}", f"approved_by={approved_by}", f"approval_date={date}"]
    lines += [f"{rel}_sha256={sha256(root / rel)}" for rel in locked_paths(root)]
    return "\n".join(lines) + "\n"


def check(root: Path = REPO_ROOT) -> list[str]:
    """Problems with the lock; an empty list means the freeze verifies."""
    lock = root / LOCK
    if not lock.exists():
        return [f"{LOCK} does not exist: the S1 protocol is not frozen"]
    rows = dict(line.split("=", 1) for line in lock.read_text().splitlines() if "=" in line)
    problems = []
    if rows.get("status") != "FROZEN_S1_PROTOCOL":
        problems.append("lock status is not FROZEN_S1_PROTOCOL")
    pinned = {k[: -len("_sha256")]: v for k, v in rows.items() if k.endswith("_sha256")}
    current = set(locked_paths(root))
    for rel in sorted(current - set(pinned)):
        problems.append(f"{rel}: added after the freeze")
    for rel, digest in sorted(pinned.items()):
        p = root / rel
        if not p.exists():
            problems.append(f"{rel}: missing")
        elif sha256(p) != digest:
            problems.append(f"{rel}: changed after the freeze")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--write", action="store_true")
    parser.add_argument("--approved-by")
    parser.add_argument("--date")
    parser.add_argument("--revision", default="v1.0", help="protocol revision, e.g. v1.0.1 after logged deviations")
    args = parser.parse_args(argv)
    if args.check:
        problems = check()
        for p in problems:
            print(p, file=sys.stderr)
        print("S1_PROTOCOL_FROZEN" if not problems else "S1_PROTOCOL_NOT_FROZEN")
        return 0 if not problems else 1
    if not (args.approved_by and args.date):
        parser.error("--write needs --approved-by and --date")
    stage = json.loads((REPO_ROOT / GENOME_CONFIG).read_text()).get("stage")
    if stage != "frozen":
        print(f"REFUSED: {GENOME_CONFIG} stage is {stage!r}, not 'frozen'.", file=sys.stderr)
        return 2
    (REPO_ROOT / LOCK).write_text(render(REPO_ROOT, args.approved_by, args.date, args.revision))
    print(f"wrote {LOCK}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
