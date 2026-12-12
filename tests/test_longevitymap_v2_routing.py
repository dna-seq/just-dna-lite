"""Longevity Map 2.1.0 keeps the name `longevitymap` but not Generation I's pathway categories.

The report's longevity section files rows under `LONGEVITY_CATEGORIES` only, so the re-curated module,
whose `category` is the system a locus acts through, must take the generic module section instead.
The categories are read from the committed spec (`data/modules/longevitymap_v2/variants.csv`), not
restated here.
"""

import logging
from itertools import combinations_with_replacement
from pathlib import Path

import polars as pl
import pytest
from fsspec.implementations.local import LocalFileSystem
from just_dna_compiler.compiler import compile_module

from just_dna_pipelines.annotation import hf_logic, hf_modules
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import (
    ModuleInfo,
    _probe_module_at_path,
    has_pair_combiner,
    module_kind,
)
from just_dna_pipelines.annotation.report_logic import (
    LONGEVITY_CATEGORIES,
    are_longevity_pathways,
    build_phenotype_report_data,
    uses_longevity_pathways,
)

SPEC = Path(__file__).resolve().parents[1] / "data" / "modules" / "longevitymap_v2"


def test_the_recurated_modules_categories_are_not_pathways() -> None:
    variants = pl.read_csv(SPEC / "variants.csv", infer_schema_length=0)
    categories = set(variants["category"].drop_nulls().to_list())
    assert categories, "the v2 spec names a category on its rows"
    # The premise the routing rests on: none of v2's categories is a Generation I pathway.
    assert categories.isdisjoint(LONGEVITY_CATEGORIES)
    assert are_longevity_pathways(categories) is False


def test_generation_one_categories_are_pathways() -> None:
    assert are_longevity_pathways(set(LONGEVITY_CATEGORIES)) is True
    assert are_longevity_pathways({"other"}) is True


def test_no_category_at_all_keeps_the_pathway_section() -> None:
    assert are_longevity_pathways(set()) is True


@pytest.mark.parametrize("extra", ["heart_vessels", "general_ageing"])
def test_one_category_outside_the_pathways_is_enough_to_leave(extra: str) -> None:
    assert are_longevity_pathways({sorted(LONGEVITY_CATEGORIES)[0], extra}) is False


# ---- uses_longevity_pathways on real module tables (the path every routing decision takes)


def _info_with_annotations(tmp_path: Path, annotations: pl.DataFrame | None) -> ModuleInfo:
    url = None
    if annotations is not None:
        path = tmp_path / "annotations.parquet"
        annotations.write_parquet(path)
        url = str(path)
    return ModuleInfo(name="longevitymap", repo_id=str(tmp_path), path=str(tmp_path), annotations_url=url)


def test_the_compiled_v2_module_takes_the_generic_section(tmp_path: Path) -> None:
    out = tmp_path / "longevitymap"
    result = compile_module(SPEC, out, resolve_with_ensembl=True, ensembl_cache=None)
    if not result.success:
        pytest.skip(f"the v2 spec did not compile on this machine: {result.errors[:1]}")
    info = _probe_module_at_path(LocalFileSystem(), str(out), "file", "longevitymap", str(out), str(out))
    assert info is not None and info.annotations_url is not None
    assert uses_longevity_pathways("longevitymap", info) is False


def test_an_annotations_table_of_generation_one_categories_keeps_the_pathway_section(tmp_path: Path) -> None:
    keys = sorted(LONGEVITY_CATEGORIES)
    annotations = pl.DataFrame({"rsid": [f"rs{i}" for i in range(len(keys) + 1)], "category": [*keys, None]})
    assert uses_longevity_pathways("longevitymap", _info_with_annotations(tmp_path, annotations)) is True


def test_an_annotations_table_without_category_keeps_the_pathway_section(tmp_path: Path) -> None:
    annotations = pl.DataFrame({"rsid": ["rs1"], "gene": ["APOE"]})
    assert uses_longevity_pathways("longevitymap", _info_with_annotations(tmp_path, annotations)) is True


def test_no_annotations_table_keeps_the_pathway_section(tmp_path: Path) -> None:
    assert uses_longevity_pathways("longevitymap", _info_with_annotations(tmp_path, None)) is True


# ---- RM8: a weights-led module's haplotype pairs are called too


@pytest.fixture(scope="module")
def compiled_v2(tmp_path_factory) -> tuple[Path, ModuleInfo]:
    out = tmp_path_factory.mktemp("v2") / "longevitymap"
    result = compile_module(SPEC, out, resolve_with_ensembl=True, ensembl_cache=None)
    if not result.success:
        pytest.skip(f"the v2 spec did not compile on this machine: {result.errors[:1]}")
    info = _probe_module_at_path(LocalFileSystem(), str(out), "file", "longevitymap", str(out), str(out))
    assert info is not None
    return out, info


def _apoe_sites(module_dir: Path) -> dict[str, tuple[str, int, str]]:
    """rsID -> (chrom, start, ref) of the module's APOE haplotype positions, from its own resolution."""
    rsids = set(pl.read_csv(SPEC / "haplotypes.csv").filter(pl.col("gene") == "APOE")["rsid"].to_list())
    resolution = pl.read_csv(SPEC / "resolution.csv", infer_schema_length=0).filter(pl.col("rsid").is_in(rsids))
    return {r["rsid"]: (r["chrom"], int(r["start"]), r["ref"]) for r in resolution.iter_rows(named=True)}


def _pairs_explaining(genotypes: dict[str, list[str]]) -> set[frozenset[str]]:
    """Every unordered haplotype pair whose alleles give the observed unphased genotype at each site."""
    haps = pl.read_csv(SPEC / "haplotypes.csv").filter(pl.col("gene") == "APOE")
    allele = {(r["haplotype_name"], r["rsid"]): r["allele"] for r in haps.iter_rows(named=True)}
    names = sorted(set(haps["haplotype_name"].to_list()))
    return {
        frozenset((a, b))
        for a, b in combinations_with_replacement(names, 2)
        if all(sorted([allele[(a, rs)], allele[(b, rs)]]) == sorted(gt) for rs, gt in genotypes.items())
    }


def test_the_v2_module_is_weights_led_and_carries_a_pair_combiner(compiled_v2) -> None:
    _, info = compiled_v2
    assert module_kind(info) == "variant"
    assert has_pair_combiner(info) is True


def test_a_weights_led_module_with_pairs_gets_its_apoe_pair_called(compiled_v2, tmp_path: Path, monkeypatch) -> None:
    module_dir, info = compiled_v2
    monkeypatch.setitem(hf_logic.MODULE_INFOS, "longevitymap", info)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [*hf_modules.DISCOVERED_MODULES, "longevitymap"])

    # Heterozygous at both APOE positions, each the reference allele and the other allele the
    # haplotype table names there.
    haps = pl.read_csv(SPEC / "haplotypes.csv").filter(pl.col("gene") == "APOE")
    sites = _apoe_sites(module_dir)
    assert len(sites) == 2, sites
    genotypes: dict[str, list[str]] = {}
    rows = []
    for rsid, (chrom, start, ref) in sorted(sites.items()):
        alleles = sorted(set(haps.filter(pl.col("rsid") == rsid)["allele"].to_list()))
        assert ref in alleles and len(alleles) == 2
        alt = next(a for a in alleles if a != ref)
        genotypes[rsid] = [ref, alt]
        rows.append({"chrom": chrom, "start": start, "rsid": None, "ref": ref, "alt": alt,
                     "filter": "PASS", "GT": "0/1", "genotype": sorted([ref, alt])})
    expected = _pairs_explaining(genotypes)
    assert len(expected) == 1, "both positions het must name one unphased pair"

    normalized = tmp_path / "sample.parquet"
    pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)}).write_parquet(normalized)
    out_dir = tmp_path / "modules"
    config = HfModuleAnnotationConfig(
        vcf_path=str(normalized), user_name="t", modules=["longevitymap"], output_dir=str(out_dir)
    )
    manifest, _ = hf_logic.annotate_vcf_with_all_modules(
        logging.getLogger("t"), normalized, config, "t", "sample", normalized
    )

    assert manifest.failed_modules == {} and manifest.skipped_modules == {}
    entry = next(m for m in manifest.modules if m.module == "longevitymap")
    # Both paths ran: the per-position rows and the pair call.
    assert entry.kind == "variant"
    assert (out_dir / "longevitymap_weights.parquet").exists()
    assert entry.phenotypes_path == str(out_dir / "longevitymap_phenotypes.parquet")
    assert manifest.phenotype_calls["longevitymap"].get("called") == 1
    assert manifest.total_phenotypes_called == 1

    report = build_phenotype_report_data(manifest, out_dir, {"longevitymap": info})
    assert [e["module_name"] for e in report] == ["longevitymap"]
    apoe = next(g for g in report[0]["genes"] if g["gene"] == "APOE")
    assert apoe["status"] == "called"
    called = {frozenset((c["haplotype_a"], c["haplotype_b"])) for c in apoe["candidates"]}
    assert called == expected
    # One answer with one text per trait the module gives that pair, every one shown.
    (pair,) = expected
    diplotypes = pl.read_csv(SPEC / "diplotypes.csv").filter(pl.col("gene") == "APOE")
    authored = diplotypes.filter(
        pl.struct("haplotype_a", "haplotype_b").map_elements(
            lambda r: frozenset((r["haplotype_a"], r["haplotype_b"])) == pair, return_dtype=pl.Boolean
        )
    )
    assert authored.height > 1, "the premise: the module gives this pair several rows"
    assert sorted(apoe["called_conclusions"]) == sorted(authored["conclusion"].to_list())
    # The pair's own result (no trait named) leads; the trait rows follow it.
    own = authored.filter(pl.col("phenotype").is_null())["conclusion"].to_list()
    assert own and apoe["called_conclusions"][: len(own)] == own

    # The positions table names, at each site, the versions whose letter there is not the reference,
    # from the module's own haplotype table (it read "reference in every version" before).
    marks = {m["rsid"]: sorted(m["marks"]) for m in report[0]["members"]}
    for rsid, (_, _, ref) in sites.items():
        marking = haps.filter((pl.col("rsid") == rsid) & (pl.col("allele") != ref))
        assert marks[rsid] == sorted(f"{r['haplotype_name']} ({r['allele']})" for r in marking.iter_rows(named=True))
        assert marks[rsid], rsid
    # Its per-position section keeps `module-longevitymap`; the pairs get their own anchor.
    assert report[0]["anchor"] != "module-longevitymap"
    assert report[0]["panel_name"] != report[0]["display_name"]


def test_a_module_without_a_combiner_writes_no_pairs(compiled_v2, tmp_path: Path, monkeypatch) -> None:
    _, info = compiled_v2
    bare = info.model_copy(update={"diplotypes_url": None})
    assert has_pair_combiner(bare) is False
    assert has_pair_combiner(info.model_copy(update={"haplotypes_url": None})) is False

