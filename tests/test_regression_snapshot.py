"""The regression gate (`scripts/regression_snapshot.py`) never calls runs that annotated nothing identical.

2026-12-23: its four modules were named as before the module store (`coronary`), discovery knew them as
`just_dna_seq__coronary`, every snapshot was the same error record, and `compare` printed IDENTICAL for a
dependency bump that had been checked against nothing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "regression_snapshot.py"


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("regression_snapshot", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_a_gate_module_is_found_by_its_store_install_key(gate) -> None:
    known = ["just_dna_seq__coronary", "just_dna_seq__thrombophilia", "local_thing"]
    assert gate.discovered_name("coronary", known) == "just_dna_seq__coronary"
    assert gate.discovered_name("local_thing", known) == "local_thing"                 # its own name first
    assert gate.discovered_name("pharmgkb", known) is None                              # not installed
    assert gate.discovered_name("thing", known) is None                                 # a suffix is not a key
    assert gate.discovered_name("coronary", known + ["other__coronary"]) is None        # two keys: no answer
    assert gate.discovered_name("coronary", ["coronary", "x__coronary"]) == "coronary"


def _write(folder: Path, name: str, record: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(record))


def test_two_error_records_are_never_identical(gate, tmp_path: Path) -> None:
    error = {"sample": "s", "module": "coronary", "error": "modules not discovered: ['coronary']"}
    _write(tmp_path / "old", "s__coronary.json", error)
    _write(tmp_path / "new", "s__coronary.json", error)
    result = CliRunner().invoke(gate.app, ["compare", str(tmp_path / "old"), str(tmp_path / "new")])
    assert result.exit_code == 1
    assert "IDENTICAL" not in result.output and "not a run" in result.output


def test_equal_runs_are_identical_and_an_empty_baseline_is_not(gate, tmp_path: Path) -> None:
    run = {"sample": "s", "module": "just_dna_seq__coronary", "manifest": {"rows": 3}, "report": {"exists": True}}
    _write(tmp_path / "old", "s__coronary.json", run)
    _write(tmp_path / "new", "s__coronary.json", run)
    same = CliRunner().invoke(gate.app, ["compare", str(tmp_path / "old"), str(tmp_path / "new")])
    assert same.exit_code == 0 and "IDENTICAL" in same.output
    _write(tmp_path / "moved", "s__coronary.json", {**run, "manifest": {"rows": 4}})
    assert CliRunner().invoke(gate.app, ["compare", str(tmp_path / "old"), str(tmp_path / "moved")]).exit_code == 1
    (tmp_path / "empty_a").mkdir()
    (tmp_path / "empty_b").mkdir()
    nothing = CliRunner().invoke(gate.app, ["compare", str(tmp_path / "empty_a"), str(tmp_path / "empty_b")])
    assert nothing.exit_code == 1 and "IDENTICAL" not in nothing.output


def test_a_snapshot_of_a_sample_that_is_not_there_exits_non_zero(gate, tmp_path: Path) -> None:
    result = CliRunner().invoke(gate.app, ["snapshot", "--out", str(tmp_path / "out"), "--user", "nobody-here",
                                           "--samples", "no-such-sample"])
    assert result.exit_code == 1
    written = [json.loads(p.read_text()) for p in (tmp_path / "out").glob("*.json")]
    assert written and all("error" in record for record in written)


def test_an_output_that_gains_the_file_spelling_columns_is_reported_not_refused(gate, tmp_path: Path) -> None:
    """A module's output has `file_start`, `file_ref`, `file_alt` and `file_genotype` only when a record was read
    from another spelling of an indel (`indel_spelling`), so the schema varies from run to run: the signature is
    still taken, the shared columns still compare equal, and the new columns are named as added."""
    plain = pl.DataFrame({"chrom": ["14", "14"], "start": [100, 200], "genotype": [["A", "G"], ["G", "GCTAT"]],
                          "module": ["m", "m"]}, schema_overrides={"start": pl.UInt32})
    respelled = plain.with_columns(
        pl.Series("file_start", [None, 202], dtype=pl.UInt32), pl.Series("file_ref", [None, "TATCT"]),
        pl.Series("file_alt", [None, "T"]), pl.Series("file_genotype", [None, ["T", "TATCT"]], dtype=pl.List(pl.String)),
    )
    plain.write_parquet(tmp_path / "plain.parquet")
    respelled.write_parquet(tmp_path / "respelled.parquet")
    before = gate._weights_signature(tmp_path / "plain.parquet")
    after = gate._weights_signature(tmp_path / "respelled.parquet")

    assert {name: after["column_hashes"][name] for name in plain.columns} == before["column_hashes"]
    differences = gate._diff({"weights": before}, {"weights": after}, "s__m.json")
    added = sorted(d.split(":")[0].rsplit(".", 1)[1] for d in differences)
    assert added == sorted(2 * ["file_alt", "file_genotype", "file_ref", "file_start"])   # schema and hash, each
    assert all(": added (" in d for d in differences)
