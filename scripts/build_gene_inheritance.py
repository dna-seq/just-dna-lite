"""Write `annotation/gene_inheritance.tsv`: how each gene's diseases are inherited, from GenCC's public submissions.

    uv run python scripts/build_gene_inheritance.py            # downloads the current export
    uv run python scripts/build_gene_inheritance.py FILE.csv   # reads one already here

GenCC (https://thegencc.org) gathers the gene and disease relations of ClinGen, Orphanet and others, under CC0.
A mode counts where some submitter grades the relation Definitive, Strong or Moderate.
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date
from pathlib import Path

import polars as pl
import requests

URL = "https://search.thegencc.org/download/action/submissions-export-csv"
OUT = Path(__file__).parents[1] / "just-dna-pipelines/src/just_dna_pipelines/annotation/gene_inheritance.tsv"
GRADES = ("Definitive", "Strong", "Moderate")
MODES = {"Autosomal recessive": "recessive", "Autosomal dominant": "dominant", "Semidominant": "dominant",
         "X-linked": "x_linked", "X-linked recessive": "x_linked"}


def gene_modes(submissions: pl.DataFrame) -> pl.DataFrame:
    """One row per gene, its modes joined with a comma; a mode of another kind (mitochondrial) reads ``other``."""
    return (submissions.filter(pl.col("classification_title").is_in(GRADES) & (pl.col("moi_title") != "Unknown"))
            .select(gene="gene_symbol", mode=pl.col("moi_title").replace_strict(MODES, default="other"))
            .unique().sort("gene", "mode").group_by("gene", maintain_order=True).agg(pl.col("mode").str.join(",")))


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "gencc.csv"
        if len(sys.argv) < 2:
            answer = requests.get(URL, timeout=120)
            answer.raise_for_status()
            source.write_bytes(answer.content)
        table = gene_modes(pl.read_csv(source, infer_schema_length=0))
    OUT.write_text(f"# GenCC submissions (https://thegencc.org), CC0 1.0, read {date.today().isoformat()}\n"
                   + table.write_csv(separator="\t"), encoding="utf-8")
    print(f"{table.height} genes written to {OUT}")


if __name__ == "__main__":
    main()
