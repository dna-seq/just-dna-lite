"""V7, known-answer synthetic genomes (RM17): the real engine on a module's own authored genotypes."""

import shutil
from pathlib import Path

import polars as pl
import pytest
from just_dna_compiler.compiler import compile_module

from just_dna_pipelines.annotation import hf_logic, hf_modules
from just_dna_pipelines.validation import known_answer
from just_dna_pipelines.validation.known_answer import _authored_sites, _callsets, known_answer_check
from just_dna_pipelines.validation.result import wilson_interval

SPEC = Path(__file__).parent / "fixtures" / "meta" / "pleiotropy_tradeoff"


@pytest.fixture(scope="module")
def compiled(tmp_path_factory) -> Path:
    spec = tmp_path_factory.mktemp("spec") / "pleiotropy_tradeoff"
    shutil.copytree(SPEC, spec)
    (spec / "meta.csv").unlink(missing_ok=True)
    out = tmp_path_factory.mktemp("compiled") / "pleiotropy_tradeoff"
    compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)
    return out


def test_every_authored_genotype_comes_back_matched(compiled: Path) -> None:
    lead = pl.read_parquet(compiled / "weights.parquet")
    sites, skipped = _authored_sites(lead)
    authored = sum(len(g) for g in sites.values())
    discovered = list(hf_modules.DISCOVERED_MODULES)
    result = known_answer_check(compiled).as_dict()
    assert result["n"] == authored and authored > 0
    assert (result["agreeing"], result["disagreeing"]) == (authored, 0), result["disagreements"]
    assert sum(skipped.values()) == result["unknown"]
    assert result["wilson_95"][1] == 1.0 and result["wilson_95"][0] > 0
    # The check leaves discovery as it found it.
    assert hf_modules.DISCOVERED_MODULES == discovered and "pleiotropy_tradeoff" not in hf_logic.MODULE_INFOS


def test_a_broken_join_shows_as_disagreement_never_as_agreement(compiled: Path, monkeypatch) -> None:
    """If the engine stopped matching (here: it writes nothing), every genotype is a disagreement."""
    monkeypatch.setattr(known_answer.hf_logic, "annotate_vcf_with_all_modules", lambda *a, **k: None)
    result = known_answer_check(compiled).as_dict()
    assert result["agreeing"] == 0 and result["disagreeing"] == result["n"] > 0


def test_each_sample_carries_one_genotype_per_site() -> None:
    sites = {("1", 100, "C"): [("C", "C"), ("C", "T"), ("T", "T")], ("2", 5, "G"): [("A", "G")]}
    samples = _callsets(sites)
    assert len(samples) == 3
    assert [r["GT"] for r in samples[0]] == ["0/0", "0/1"] and samples[0][1]["alt"] == "A"
    assert [r["GT"] for r in samples[2]] == ["1/1"] and samples[2][0]["alt"] == "T"
    assert samples[0][0]["alt"] is None


def test_rows_the_engine_cannot_place_are_not_assessed() -> None:
    lead = pl.DataFrame({"chrom": [None, "1", "1", "1"], "start": [None, 10, 20, 30], "ref": [None, "A", "C", "G"],
                         "genotype": [["A", "A"], ["A", "G"], ["C", "T"], ["G"]], "locus_count": [1, 2, 1, 1],
                         "phased": [False, False, True, False]},
                        schema_overrides={"start": pl.UInt32})
    sites, skipped = _authored_sites(lead)
    assert sites == {}
    assert skipped == {"no coordinates": 1, "expansion member (locus_count > 1)": 1, "phased genotype": 1,
                       "not a diploid genotype": 1}


@pytest.mark.parametrize(("agree", "n", "interval"), [(0, 0, (None, None)), (24, 24, (0.862, 1.0)),
                                                       (5, 10, (0.2366, 0.7634))])
def test_the_wilson_interval(agree: int, n: int, interval) -> None:
    assert wilson_interval(agree, n) == pytest.approx(interval, abs=1e-3) if n else wilson_interval(agree, n) == interval
