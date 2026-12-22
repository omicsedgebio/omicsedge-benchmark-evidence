"""Frozen values from docs/s1/protocol_v1.0.md, each with its section.

These are copied, not chosen. A test checks that each one still appears in
the protocol text, so the code and the protocol cannot drift apart silently.
"""

from __future__ import annotations

# Section 3: common unit and comparisons.
HEADLINE_SIDE = "QUERY"
Q1_COMPARISON = "truth:happy"  # hap.py v4.2.1 vs v5.0q, s1-gt-allele-exact/0.2.0
H3_TRUTH_COMPARISON = "truth:happy_allele_level"  # same, s1-allele-level/0.1.0
H3_ENGINE_COMPARISON = "engine:v4.2.1"  # hap.py vs aardvark, v4.2.1 truth
AARDVARK_TRUTH_COMPARISON = "truth:aardvark"  # cross-engine check of Q1 (section 8.2)
ENGINE_V5_COMPARISON = "engine:v5.0q"  # sensitivity only (section 8.2)

CONFIRMATORY_SAMPLE = "HG002"
EXPECTED_HG002_POOL = 62

CONTEXTS = ("NON_DIFFICULT", "HOMOPOLYMER", "TANDEM_REPEAT", "LOW_MAPPABILITY",
            "SEGMENTAL_DUPLICATION")
H1_CLASSES = ("DIFFICULT", "NON_DIFFICULT")

# Section 3 thresholds.
H2_MEDIAN_THRESHOLD = 0.001  # 0.1%
H2_CONTEXT_THRESHOLD = 0.01  # 1%
H1_RATIO_THRESHOLD = 5.0
H1_CI_LOWER_THRESHOLD = 1.0
H3_ALPHA = 0.05
H5_WILSON_LOWER_THRESHOLD = 0.5

# Section 3 bootstrap.
BOOTSTRAP_B = 10_000
BOOTSTRAP_SEED = 20261222
CI_LEVEL = 0.95

# Section 8.1 reproduction gate.
GATE_SAMPLES = ("HG003", "HG004")
GATE_TRUTH = "v4.2.1"
GATE_MEDIAN_ABS_PP = 0.5
GATE_OUTLIER_PP = 2.0
GATE_TYPES = ("SNP", "INDEL")
GATE_FILTER = "PASS"

# Section 8.4 curation.
CURATION_N = 200
CURATION_SEED = 20261224
REREVIEW_N = 40
REREVIEW_SEED = 20261225
REREVIEW_MIN_DAYS = 14

# Section 6.7 variant type and indel length bins (bp).
INDEL_BINS = ((1, 5), (6, 15), (16, 49))

# Section 10 stop rule.
MAX_MECHANICAL_FAILURE_FRACTION = 0.10
