"""An imputed file (GitHub issue 77) and a gVCF (issue 76) as a report speaks of them, from the file to the page.

Each is normalized, annotated by the real engine with a small module and rendered, so the words on the page rest on what
just-vcf recorded of the file and not on a flag set by the test."""

from __future__ import annotations

import json
import logging
import re
from html import unescape
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation import compare_report, hf_logic, hf_modules, report_check, report_logic, restoration
from just_dna_pipelines.annotation.deferred_rows import restore_rows
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters

MODULE = "small_mod"
HEADER = """##fileformat=VCFv4.2
{source}##contig=<ID=chr1,length=248956422>
##contig=<ID=chr2,length=242193529>
##contig=<ID=chr3,length=198295559>
##FILTER=<ID=PASS,Description="All filters passed">
##INFO=<ID=END,Number=1,Type=Integer,Description="End of a reference block">
##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">
##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">
##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">
##FORMAT=<ID=MIN_DP,Number=1,Type=Integer,Description="Minimum depth">
##FORMAT=<ID=DS,Number=A,Type=Float,Description="Estimated dose">
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1
"""
IMPUTED = ["chr1\t1000\trs1\tA\tG\t.\tPASS\tDR2=0.31;R2=0.31;IMP\tGT:DS\t0|1:1.0", "chr2\t2000\trs2\tC\tT\t.\tPASS\tDR2=0.31;R2=0.31;IMP\tGT:DS\t1|1:1.8"]
MEASURED = ["chr1\t1000\trs1\tA\tG\t50\tPASS\t.\tGT:GQ:DP\t0/1:50:30", "chr2\t2000\trs2\tC\tT\t50\tPASS\t.\tGT:GQ:DP\t1/1:50:30"]
GVCF = ["chr1\t1000\trs1\tA\tG,<NON_REF>\t50\tPASS\t.\tGT:GQ:DP\t0/1:50:30", "chr2\t2000\trs2\tC\tT,<NON_REF>\t50\tPASS\t.\tGT:GQ:DP\t1/1:50:30",
        "chr3\t2900\t.\tA\t<NON_REF>\t.\t.\tEND=3100\tGT:GQ:MIN_DP\t0/0:99:29"]
FIELDS = """##INFO=<ID=DR2,Number=A,Type=Float,Description="Dosage R-Squared">
##INFO=<ID=R2,Number=1,Type=Float,Description="Estimated imputation accuracy">
##INFO=<ID=IMP,Number=0,Type=Flag,Description="Imputed marker">
"""
SOURCES = {"minimac": "##source=Minimac4.v1.0.2\n" + FIELDS, "beagle": '##source="beagle.22Jul22.46e.jar"\n' + FIELDS}


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Normalize, annotate and report one file; the module has a risk row at each listed place and one at a third."""
    lead = tmp_path / "module" / "weights.parquet"
    lead.parent.mkdir()
    places = [("rs1", "1", 1000, "A", "G", ["A", "G"]), ("rs2", "2", 2000, "C", "T", ["T", "T"]), ("rs3", "3", 3000, "A", "C", ["A", "A"])]
    pl.DataFrame({"module": [MODULE] * 3, "rsid": [p[0] for p in places], "chrom": [p[1] for p in places],
                  "start": [p[2] for p in places], "ref": [p[3] for p in places], "alts": [[p[4]] for p in places],
                  "genotype": [p[5] for p in places], "weight": [0.0] * 3, "state": ["risk"] * 3, "direction": ["risk"] * 3,
                  "phenotype": ["a made-up finding"] * 3, "gene": ["GENE"] * 3},
                 schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    info = ModuleInfo(name=MODULE, repo_id="org/repo", path=str(lead.parent), weights_url=str(lead))
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [MODULE])
    monkeypatch.setattr(hf_logic, "MODULE_INFOS", {MODULE: info})
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {MODULE: info})
    monkeypatch.setattr(report_logic, "sample_ancestry", lambda sample_dir: None)
    monkeypatch.setattr(restoration, "load_hard_regions", lambda: (None, "not loaded in this test"))
    for step in ("apply_variant_biology", "apply_variant_expression"):
        monkeypatch.setattr(report_logic, step, lambda rows: 0)
    monkeypatch.setattr(report_logic, "read_ahead", lambda rows: None)
    monkeypatch.setattr(report_logic, "apply_common_susceptibilities", lambda rows: [])

    def go(name: str, records: list[str], source: str = "") -> tuple[Path, str]:
        folder = tmp_path / name
        vcf = tmp_path / f"{name}.vcf"
        vcf.write_text(HEADER.format(source=source) + "\n".join(records) + "\n", encoding="utf-8")
        result = normalize_vcf(vcf, QualityFilters(pass_filters=["PASS", "."]), folder, run_tag="t")
        hf_logic.annotate_vcf_with_all_modules(
            logging.getLogger(__name__), vcf_path=result.output_path, user_name="u", sample_name=name,
            config=HfModuleAnnotationConfig(modules=[MODULE], output_dir=str(folder / "modules"), user_name="u"),
            normalized_parquet_path=result.output_path)
        page = report_logic.generate_longevity_report(folder / "modules", folder / "report.html", module_names=[MODULE])
        return folder, " ".join(page.read_text(encoding="utf-8").split())
    return go


def _cells(html: str) -> list[str]:
    return re.findall(r'<td class="genotype-cell".*?</td>', html)


@pytest.mark.parametrize("program", sorted(SOURCES))
def test_an_imputed_file_opens_on_a_notice_and_no_result_of_it_is_said_to_be_read_directly(run, program) -> None:
    folder, html = run(program, IMPUTED, SOURCES[program])
    assert json.loads((folder / restoration.VCF_FACET_NAME).read_text(encoding="utf-8"))["callset_type"] == "imputed"
    cells = _cells(html)
    assert len(cells) == 2 and all('class="imputed-badge"' in c and "read directly" not in c for c in cells)
    assert html.index('id="imputed-file"') < html.index(cells[0])
    assert "Your file is imputed: many of its genotypes may not have been measured." in html
    record = json.loads((folder / "report.manifest.json").read_text(encoding="utf-8"))
    assert [(r["call_status"], r["imputed"]) for r in record["rows"]] == [("called", True)] * 2
    assert not [f for f in report_check.check_report(folder / "report.html", layout=False) if f.outcome == "failed"]


def test_a_measured_file_says_nothing_of_imputation(run) -> None:
    folder, html = run("measured", MEASURED)
    assert all("read directly" in c and "imputed-badge" not in c for c in _cells(html)) and len(_cells(html)) == 2
    assert 'id="imputed-file"' not in html and 'class="gvcf-note"' not in html


def test_a_gvcf_is_not_said_to_list_only_differences_nor_its_test_to_have_given_no_result(run) -> None:
    """Issue 76: the place lay in a well-read `0/0` block, and the page said "your test gave no result here"."""
    folder, html = run("gvcf", GVCF)
    assert 'class="gvcf-note"' in html and "lists only the places where your DNA differs" not in html
    assert report_logic.COVERAGE_REASON_TEXT["restoration_off"] in html and "your test gave no result here" not in html


def test_a_comparison_names_the_person_with_the_imputed_file_and_marks_their_results_alone(run, tmp_path) -> None:
    imputed, _ = run("guessed", IMPUTED, SOURCES["minimac"])
    measured, _ = run("measured", MEASURED)
    built = compare_report.build_comparison([imputed, measured], ["Ann", "Ben"])
    assert built["context"]["imputed_people"] == ["Ann"]
    page = compare_report.write_comparison([imputed, measured], ["Ann", "Ben"], tmp_path / "out")
    html = unescape(" ".join(restore_rows(page.read_text(encoding="utf-8")).split()))
    assert "Ann's file is imputed" in html and "Ben's file is imputed" not in html and "Your file is imputed" not in html
    for label, own, other in (("Ann", "imputed-badge", "read directly"), ("Ben", "read directly", "imputed-badge")):
        cells = [c for c in re.findall(r'<td class="genotype-cell[^>]*>.*?</td>', html) if f'data-person="{label}"' in c]
        assert len(cells) == 2 and all(own in c and other not in c for c in cells), label
