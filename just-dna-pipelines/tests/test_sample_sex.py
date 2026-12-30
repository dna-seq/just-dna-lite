"""A sample's sex read from its normalized file (`annotation.sample_sex`), on synthetic calls whose truth is the
construction: how many X chromosomes the depth and the heterozygous share were written for."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import polars as pl
import pytest

from just_dna_pipelines.annotation.sample_sex import read_sex

GENOME: dict[str, Any] = {"assembly_label": "GRCh38", "callset_type": "wgs"}
ROWS = 1_500


def _rows(chrom: str, first: int, depth: int, het_every: Optional[int], haploid: bool = False, rows: int = ROWS) -> list[dict]:
    """*rows* A>G calls: one in *het_every* heterozygous (None: none), the rest carrying two copies."""
    out = []
    for i in range(rows):
        het = het_every is not None and i % het_every == 0
        gt = "1" if haploid else "0/1" if het else "1/1"
        out.append({"chrom": chrom, "start": first + i * 1_000, "ref": "A", "alt": "G", "GT": gt, "DP": depth})
    return out


def _write(path: Path, *parts: list[dict]) -> Path:
    schema = {"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String, "GT": pl.String,
              "DP": pl.Int32}
    pl.DataFrame([row for part in parts for row in part], schema=schema).write_parquet(path)
    return path


CHR20 = _rows("20", 1_000_000, 30, 2)
WOMANS_X = _rows("X", 5_000_000, 30, 2)
MANS_X = _rows("X", 5_000_000, 15, 100)


def test_two_x_read_female_and_one_reads_male(tmp_path: Path) -> None:
    assert read_sex(_write(tmp_path / "w", CHR20, WOMANS_X), GENOME).sex == "Female"
    assert read_sex(_write(tmp_path / "m", CHR20, MANS_X), GENOME).sex == "Male"
    assert read_sex(_write(tmp_path / "h", CHR20, _rows("X", 5_000_000, 15, None, haploid=True)), GENOME).sex == "Male"


def test_reads_that_stray_onto_a_womans_y_do_not_change_the_answer(tmp_path: Path) -> None:
    """A real two-X genome held 1,349 calls on Y at 1.2 times the depth of chromosome 20 after the quality filter."""
    stray = _rows("Y", 7_000_000, 36, 2)
    assert read_sex(_write(tmp_path / "w", CHR20, WOMANS_X, stray), GENOME).sex == "Female"


def test_a_single_x_the_caller_wrote_is_never_read_as_two(tmp_path: Path) -> None:
    """In a thin genome the filter keeps only the deepest calls of a single X, whose depth then looks like two."""
    thin = _write(tmp_path / "t", _rows("20", 1_000_000, 12, 2), _rows("X", 5_000_000, 11, None, haploid=True))
    found = read_sex(thin, GENOME)
    assert found.sex is None and "its caller wrote one" in found.basis


@pytest.mark.parametrize(("facet", "x"), [
    (GENOME | {"callset_type": "wes"}, WOMANS_X),              # an exome's depths are not what the thresholds were set on
    (GENOME | {"callset_type": None}, WOMANS_X),
    ({"assembly_label": None, "callset_type": "wgs"}, WOMANS_X),
    (GENOME | {"species": "bos_taurus"}, WOMANS_X),            # no cow of known sex has been read yet
    (GENOME, _rows("X", 5_000_000, 30, 2, rows=50)),           # too few calls
    (GENOME, _rows("X", 5_000_000, 15, 2)),                    # one X by depth, two by its heterozygous calls
    (GENOME, []),
])
def test_a_file_that_does_not_settle_it_gives_no_sex_and_says_why(tmp_path: Path, facet: dict, x: list[dict]) -> None:
    found = read_sex(_write(tmp_path / "f", CHR20, x), facet)
    assert found.sex is None and found.basis


def test_a_chip_is_read_from_its_letters(tmp_path: Path) -> None:
    chip = {"assembly_label": "GRCh38", "callset_type": "array"}
    letters = [r | {"DP": None} for n in range(1, 6) for r in _rows(str(n), 1_000_000, 0, 3)]
    x = [r | {"DP": None} for r in _rows("X", 5_000_000, 0, 3)]
    one = [r | {"DP": None} for r in _rows("X", 5_000_000, 0, None)]
    assert read_sex(_write(tmp_path / "w", letters, x), chip).sex == "Female"
    assert read_sex(_write(tmp_path / "m", letters, one), chip).sex == "Male"


# As just-vcf leaves them: it names a callset type for few animals, and a dog lifted from its older reference is "wgs".
DOG: dict[str, Any] = {"assembly_label": "ROS_Cfam_1.0", "callset_type": None, "species": "canis_lupus_familiaris"}
CAT: dict[str, Any] = {"assembly_label": "F.catus_Fca126_mat1.0", "callset_type": None, "species": "felis_catus"}


def _calls(chrom: str, first: int, step: int, rows: int, depth: int, gt: str = "1/1") -> pl.DataFrame:
    """*rows* calls of one kind, *step* bases apart."""
    return pl.select(chrom=pl.lit(chrom), start=pl.int_range(0, rows) * step + first, ref=pl.lit("A"), alt=pl.lit("G"),
                     GT=pl.lit(gt), DP=pl.lit(depth, dtype=pl.Int32)).with_columns(pl.col("start").cast(pl.UInt32))


def _animal(path: Path, *parts: pl.DataFrame) -> Path:
    pl.concat(parts).write_parquet(path)
    return path


@pytest.mark.parametrize("kind", [None, "wgs"])
@pytest.mark.parametrize(("chr20", "x", "haploid", "sex"), [
    (30, 30, False, "Female"), (30, 15, False, "Male"), (30, 15, True, "Male"),
    (12, 9, False, "Male"),                 # no two-X dog came this low, however thin its genome
    (16, 15, False, None),                  # thinly read: the depth filter lifts a single X this far
    (30, 25, False, None),                  # between the cuts
    (30, 45, False, None),                  # more than two
    (30, 30, True, None),                   # its caller wrote one X, only depth says two
])
def test_a_dog_is_read_from_the_depth_of_its_x(tmp_path: Path, kind: Optional[str], chr20: int, x: int, haploid: bool,
                                               sex: Optional[str]) -> None:
    """Its heterozygous share is left out: an inbred female has as few as a male."""
    dog = _animal(tmp_path / "d", _calls("20", 1_000_000, 1_000, 40_000, chr20),
                  _calls("X", 8_000_000, 1_000, 5_000, x, "1" if haploid else "1/1"))
    found = read_sex(dog, DOG | {"callset_type": kind})
    assert found.sex == sex and found.basis


def test_a_dogs_shared_end_of_x_and_a_file_of_few_places_say_nothing(tmp_path: Path) -> None:
    """A male carries the shared end twice, on X and on Y, so it reads at full depth in both sexes."""
    chr20, shared = _calls("20", 1_000_000, 1_000, 40_000, 30), _calls("X", 1_000_000, 1_000, 5_000, 30)
    male = _animal(tmp_path / "m", chr20, shared, _calls("X", 8_000_000, 1_000, 5_000, 15))
    assert read_sex(male, DOG).sex == "Male"
    assert read_sex(_animal(tmp_path / "s", chr20, shared), DOG).sex is None
    assert read_sex(male, DOG | {"callset_type": "wes"}).sex is None
    exome = _animal(tmp_path / "e", chr20.head(4_000), _calls("X", 8_000_000, 1_000, 5_000, 15))
    assert read_sex(exome, DOG).sex is None


@pytest.mark.parametrize(("x", "sex"), [(38, "Female"), (21, "Male"), (31, None)])
def test_a_cat_is_read_against_its_own_chromosomes(tmp_path: Path, x: int, sex: Optional[str]) -> None:
    """A cat's chromosomes have letters, and the shared end of its X reaches further than a dog's."""
    cat = _animal(tmp_path / "c", *(_calls(name, 1_000_000, 100, 200_000, 40) for name in ("A1", "B4", "F2")),
                  _calls("X", 1_000_000, 1_000, 7_500, 80), _calls("X", 9_000_000, 1_000, 5_000, x))
    found = read_sex(cat, CAT)
    assert found.sex == sex and found.basis
