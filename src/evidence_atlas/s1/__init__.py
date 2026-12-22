"""Evidence Atlas Study S1: benchmark verdict stability (in development).

S1 compares how the *same* callset is classified under two benchmark
configurations (for example GIAB v4.2.1 vs v5.0q truth, or two comparison
engines) and records, event by event, whether the verdict changed.

Nothing in this package modifies Evidence Atlas v1.0.0 or the frozen M0
protocol. Status: protocol draft, not frozen; no confirmatory results.
"""

from .verdict_flip import (  # noqa: F401
    TOOL_VERSION,
    compare_runs,
    read_happy_vcf,
    read_regions,
)
