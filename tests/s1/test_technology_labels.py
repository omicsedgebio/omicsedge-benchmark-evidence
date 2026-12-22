"""The committed technology labels must be exactly what the rules produce."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "s1" / "build_technology_labels.py"
_spec = importlib.util.spec_from_file_location("build_technology_labels", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

METHODS_SHA256 = "cfeb512358133c128f788453933b938f13ba77835a539f1eacf62238bb1c8740"


def test_methods_source_is_the_nist_file():
    assert hashlib.sha256(mod.METHODS.read_bytes()).hexdigest() == METHODS_SHA256


def test_committed_labels_match_rules():
    with mod.OUT.open(newline="") as handle:
        committed = list(csv.DictReader(handle, delimiter="\t"))
    assert committed == mod.build()
    assert len(committed) == 64
    allowed = {"ILLUMINA", "PACBIO", "ONT", "MULTI", "UNRESOLVED"}
    assert {r["technology"] for r in committed} <= allowed
    assert all(r["basis"] for r in committed)


@pytest.mark.parametrize(
    "name, mapper, expected",
    [
        ("DeepVariant Illumina", "BWA", ("ILLUMINA", "SUBMISSION_NAME")),
        ("Illumina-Pacbio-asmMHC v2", "BWA, minimap2", ("MULTI", "SUBMISSION_NAME:ILLUMINA+PACBIO")),
        ("PEPPER-DeepVariant (ONT_9to6)", "minimap2", ("ONT", "SUBMISSION_NAME")),
        ("A-B-D", "BWA bwa mem -c 250", ("ILLUMINA", "MAPPER_INFERRED")),
        ("McGill v1", "pbmm2 --preset CCS", ("PACBIO", "MAPPER_INFERRED")),
        ("winnowmap-deepvariant", "winnowmap default", ("UNRESOLVED", "AMBIGUOUS_MAPPER")),
        ("Something", "", ("UNRESOLVED", "NO_TECHNOLOGY_SIGNAL")),
    ],
)
def test_label_rules(name, mapper, expected):
    assert mod.label(name, mapper) == expected
