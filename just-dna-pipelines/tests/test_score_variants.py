"""The table of variants that move one person's polygenic score most (`annotation.score_variants`)."""

from pathlib import Path

import polars as pl
import pytest
from just_prs import contributions

from just_dna_pipelines.annotation import score_variants
from just_dna_pipelines.annotation.score_variants import ScoreVariantsRequest, write_score_variants


class _Catalog:
    """just-prs's catalog without its downloads."""

    def __init__(self, cache_dir: Path) -> None:
        pass

    def prepare_reference_universe(self, build: str) -> None:
        return None

    def resolve_strand_flips(self, flips: None, build: str) -> None:
        return None


@pytest.fixture
def genome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A parquet as normalization writes it (the position is `start`) and a score of four variants, one not in it."""
    normalized = tmp_path / "user_vcf_normalized.parquet"
    pl.DataFrame({"chrom": ["1", "1", "2"], "start": [100, 200, 300], "end": [100, 200, 300], "rsid": [None, "rs2", None],
                  "ref": ["A", "C", "G"], "alt": ["G", "T", "A"], "GT": ["0/1", "1/1", "0/1"], "filter": ["PASS"] * 3,
                  "genotype": [["A", "G"], ["T", "T"], ["A", "G"]]}).write_parquet(normalized)
    scoring = pl.DataFrame({"hm_chr": ["1", "1", "2", "3"], "hm_pos": [100, 200, 300, 400],
                            "effect_allele": ["G", "T", "A", "C"], "other_allele": ["A", "C", "G", "T"],
                            "effect_weight": [0.1, -0.4, 0.3, 9.0]}).lazy()
    monkeypatch.setattr(contributions, "_resolve_scoring", lambda *args: scoring)
    monkeypatch.setattr(score_variants, "PRSCatalog", _Catalog)
    monkeypatch.setattr(score_variants, "partial_file", lambda path: "")
    return normalized


def test_every_variant_adds_up_to_the_score_and_the_largest_come_first(genome: Path, tmp_path: Path) -> None:
    output = tmp_path / "all.csv"
    score = write_score_variants(ScoreVariantsRequest(normalized=genome, pgs_id="PGS000001", output=output))
    table = pl.read_csv(output)
    assert score == pytest.approx(0.1 * 1 - 0.4 * 2 + 0.3 * 1) == pytest.approx(table["contribution"].sum())
    counted = table.filter(pl.col("contribution") != 0)
    assert counted["pos"].to_list() == [200, 300, 100]
    assert list(tmp_path.glob("all*")) == [output]                              # no parquet left beside the CSV


def test_only_the_largest_are_kept_when_a_number_is_asked(genome: Path, tmp_path: Path) -> None:
    output = tmp_path / "top.parquet"
    write_score_variants(ScoreVariantsRequest(normalized=genome, pgs_id="PGS000001", top=2, output=output))
    assert pl.read_parquet(output)["pos"].to_list() == [200, 300]
