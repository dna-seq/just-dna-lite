"""MONDO ids beside a ClinVar module's condition names, paired as ClinVar's own release file pairs them."""

import csv
import gzip
import hashlib
from pathlib import Path

import pytest
from just_dna_format.vocab import validate_trait_ids
from just_dna_pipelines.v1_port import clinvar_conditions
from just_dna_pipelines.v1_port.clinvar_conditions import ClinVarReleaseUnavailable, release_vcf, write_condition_ids
from just_dna_pipelines.v1_port.clinvar_panel import PanelBuild, _module_spec_yaml, _write_log

RECORDS = [
    # Three conditions in one record: no MONDO id, one, and none again; the order is what pairs them.
    ("not_provided|Hypertrophic_cardiomyopathy_1|not_specified",
     "MedGen:C3661900|MONDO:MONDO:0008647,MedGen:C3495498,OMIM:192600|MedGen:CN169374"),
    ("Dilated_cardiomyopathy_1S", "MONDO:MONDO:0013262,MedGen:C1834481"),
    # One name, two ids across records.
    ("Two_meanings", "MONDO:MONDO:0000001"), ("Two_meanings", "MONDO:MONDO:0000002"),
    # Lists of different lengths pair nothing.
    ("Broken_one|Broken_two", "MONDO:MONDO:0000003"),
]


def _vcf(path: Path) -> Path:
    with gzip.open(path, "wt", encoding="utf-8") as out:
        out.write("##fileformat=VCFv4.1\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n")
        for n, (names, ids) in enumerate(RECORDS):
            out.write(f"14\t{n + 1}\t{n}\tG\tA\t.\t.\tALLELEID=1;CLNDISDB={ids};CLNDN={names};CLNSIG=Pathogenic\n")
    return path


def _spec(tmp_path: Path, conditions: list[str], given: str = "") -> Path:
    with (tmp_path / "variants.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["rsid", "genotype", "phenotype", "trait_efo_id"])
        writer.writerows([[f"rs{n}", "A/G", c, given] for n, c in enumerate(conditions)])
    return tmp_path


def _ids(tmp_path: Path) -> list[str]:
    with (tmp_path / "variants.csv").open(newline="", encoding="utf-8") as handle:
        return [row["trait_efo_id"] for row in csv.DictReader(handle)]


def test_each_condition_gets_the_id_clinvar_states_for_it(tmp_path: Path) -> None:
    both = "Hypertrophic cardiomyopathy 1|not provided|Dilated cardiomyopathy 1S"
    spec = _spec(tmp_path, [both, "not provided", "Two meanings", "Broken one", "Unknown to ClinVar", ""])
    result = write_condition_ids(spec, _vcf(tmp_path / "c.vcf.gz"))
    assert _ids(tmp_path) == ["MONDO_0008647;MONDO_0013262", "", "", "", "", ""]
    validate_trait_ids(_ids(tmp_path)[0])
    assert (result.rows, result.rows_with_ids, result.names_with_id) == (6, 1, 2)
    assert result.names_with_several_ids == ["Two meanings"]


def test_an_authored_id_is_kept(tmp_path: Path) -> None:
    write_condition_ids(_spec(tmp_path, ["Dilated cardiomyopathy 1S"], given="EFO_0000001"), _vcf(tmp_path / "c.vcf.gz"))
    assert _ids(tmp_path) == ["EFO_0000001"]


class _Answer:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self): return self
    def __exit__(self, *_): return None
    def raise_for_status(self) -> None: return None
    def iter_content(self, _): yield self.body


def test_only_the_release_the_snapshot_was_built_from_is_read(tmp_path: Path, monkeypatch) -> None:
    good = _vcf(tmp_path / "source.vcf.gz").read_bytes()
    release = {"clinvar_file_date": "2026-11-15", "source_sha256": hashlib.sha256(good).hexdigest()}
    asked: list[str] = []

    def answer(url: str, **_) -> _Answer:
        asked.append(url)
        return _Answer(good if "archive_2.0" in url else b"another release")

    monkeypatch.setattr(clinvar_conditions.requests, "get", answer)
    path = release_vcf(release, tmp_path / "cache")
    assert path.read_bytes() == good and len(asked) == 2
    assert release_vcf(release, tmp_path / "cache") == path and len(asked) == 2      # kept, not fetched again
    with pytest.raises(ClinVarReleaseUnavailable, match="another file"):
        release_vcf({**release, "source_sha256": "0" * 64}, tmp_path / "other")
    assert not list((tmp_path / "other").iterdir())
    with pytest.raises(ClinVarReleaseUnavailable):
        release_vcf({}, tmp_path / "none")


def test_the_asked_version_is_written_and_the_log_names_no_folder(tmp_path: Path) -> None:
    assert 'version: 2.1.5' in _module_spec_yaml("cardio", ["MYH7"], {}, 1, "2.1.5")
    snapshot = tmp_path / "home" / "clinvar"
    _write_log(tmp_path, PanelBuild(name="cardio", output_dir=tmp_path), {"dataset": "clinvar_2026-11-15"}, snapshot)
    log = (tmp_path / "clinvar_panel.log").read_text(encoding="utf-8")
    assert "snapshot: clinvar_2026-11-15" in log and str(tmp_path) not in log
