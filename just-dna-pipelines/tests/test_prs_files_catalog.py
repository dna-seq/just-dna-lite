"""One just-prs catalog per process: what it could not fetch is asked for once, however many people are scored."""

from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from just_dna_pipelines import sample_ancestry
from just_dna_pipelines.annotation import module_prs


def test_several_people_share_one_catalog_and_its_failed_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four new catalogs in one comparison tried the same missing sheet four times."""
    fetches: list[Path] = []

    class Catalog:
        def __init__(self, cache_dir: Path) -> None:
            self.cache_dir, self._tried = cache_dir, False

        def _sheet(self) -> None:
            if not self._tried:                          # a catalog remembers its own failure, as just-prs does
                self._tried = True
                fetches.append(self.cache_dir)

        def scores(self) -> pl.DataFrame:
            self._sheet()
            return pl.DataFrame({"pgs_id": ["PGS000018"], "trait_efo_id": ["EFO_0001645"]})

        def infer_sample_ancestry(self, **_: object) -> SimpleNamespace:
            self._sheet()
            return SimpleNamespace(superpopulation="EUR", confidence=0.99, fine_panel=None, fine_population=None,
                                   fine_confidence=None)

    for module in (module_prs, sample_ancestry):
        monkeypatch.setattr(module, "PRSCatalog", Catalog)
        monkeypatch.setattr(module, "resolve_cache_dir", lambda: tmp_path / "one")
    for _person in range(4):
        assert module_prs.score_trait_ids(["PGS000018"]) == {"PGS000018": ["EFO_0001645"]}
        assert sample_ancestry._just_prs_inferrer(pl.LazyFrame())["superpopulation"] == "EUR"
    assert fetches == [tmp_path / "one"]

    monkeypatch.setattr(module_prs, "resolve_cache_dir", lambda: tmp_path / "two")
    module_prs.score_trait_ids(["PGS000018"])            # another cache folder is another catalog
    assert fetches == [tmp_path / "one", tmp_path / "two"]
