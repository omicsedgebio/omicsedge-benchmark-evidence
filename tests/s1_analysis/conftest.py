"""Fixtures for the S1 analysis tests."""

from __future__ import annotations

import json

import pytest
from s1a_fixtures import CONFIG


@pytest.fixture
def cfg():
    return json.loads(CONFIG.read_text())


@pytest.fixture
def hg002_ids(cfg):
    return sorted(s["submission_id"] for s in cfg["samples"]["HG002"]["submissions"])
