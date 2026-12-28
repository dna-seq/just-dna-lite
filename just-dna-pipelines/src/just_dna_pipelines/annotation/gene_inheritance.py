"""Whether one copy of a disease variant concerns the person or only their children.

Anton, 2026-12-28, of a recessive condition marked *Higher risk*: "there is NO higher risk for me, but higher risk for
my possible kids. We need other visual marker". ClinVar's condition names alone cannot say it. One TTN variant is listed
for "Autosomal recessive limb-girdle muscular dystrophy" and for "Dilated cardiomyopathy 1G", a dominant heart disease
whose name does not say so: read by names it was called a carrier result. So the names are read together with how the
gene's diseases are inherited (`gene_inheritance.tsv`, GenCC, CC0; `scripts/build_gene_inheritance.py`), and whatever
the two do not settle stays marked as a risk.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

TABLE = Path(__file__).with_name("gene_inheritance.tsv")


@lru_cache(maxsize=1)
def _modes() -> dict[str, frozenset[str]]:
    lines = [line for line in TABLE.read_text(encoding="utf-8").splitlines() if not line.startswith("#")][1:]
    return {gene: frozenset(modes.split(",")) for gene, modes in (line.split("\t") for line in lines)}


def gene_modes(gene: Optional[str]) -> frozenset[str]:
    """The modes GenCC grades moderate or better for the gene's diseases; empty for a gene it does not list."""
    return _modes().get(gene or "", frozenset())


def settle(by_name: str, names: list[str], gene: Optional[str]) -> str:
    """The inheritance of a finding: `report_logic.inheritance_of`'s reading of its names, settled by the gene.

    ``recessive`` only where every name says it, or where the gene has recessive diseases alone and no name is a
    susceptibility (IL10 has a recessive bowel disease, and its leprosy susceptibility is not that). ``gene_both``: the
    gene has a dominant disease too, and the names do not say which this is."""
    if by_name not in ("recessive", "unknown"):
        return by_name
    if names and all("recessive" in name.lower() for name in names):
        return "recessive"
    modes = gene_modes(gene)
    if not modes or any("susceptibility" in name.lower() for name in names):
        return by_name
    if modes == {"recessive"}:
        return "recessive"
    if "recessive" in modes or by_name == "recessive":
        return "gene_both"
    return {frozenset({"dominant"}): "dominant", frozenset({"x_linked"}): "x_linked"}.get(modes, by_name)
