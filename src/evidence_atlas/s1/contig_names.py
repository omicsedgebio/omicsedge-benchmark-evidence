"""Contig-name harmonisation for S1 query VCFs (protocol v1.0.1, deviation D2).

Some Truth Challenge V2 VCFs name GRCh38 chromosomes ``1, 2, ...`` rather
than ``chr1, chr2, ...``. If a header declares bare names for chromosomes
the study needs and no ``chr``-prefixed names, the VCF is renamed to the
``chr`` convention before any check. The GRCh38 length check is then applied
unchanged, so a VCF on another build is still excluded.
"""

from __future__ import annotations

import re

_CONTIG_ID = re.compile(r"^##contig=<.*?\bID=([^,>]+)")
_BARE = [str(i) for i in range(1, 23)] + ["X", "Y"]


def declared_contigs(header_text: str) -> list[str]:
    out = []
    for line in header_text.splitlines():
        m = _CONTIG_ID.match(line)
        if m:
            out.append(m.group(1))
    return out


def bare_to_chr_map(header_text: str, wanted: list[str]) -> dict[str, str] | None:
    """Rename map ``{"1": "chr1", ...}`` if the header uses bare names, else None."""
    declared = set(declared_contigs(header_text))
    if any(c in declared for c in wanted):
        return None
    if not any(c.removeprefix("chr") in declared for c in wanted):
        return None
    mapping = {b: f"chr{b}" for b in _BARE if b in declared}
    if "MT" in declared:
        mapping["MT"] = "chrM"
    return mapping
