"""The PRS tab's rows for a genotyping-chip sample pass the report's own rule (`webui.state._chip_tab_row`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from just_dna_pipelines.annotation.module_prs import CHIP_PERCENTILE_MIN_MATCH
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from webui.state import _chip_tab_row


def _tab_row(share: float) -> dict:
    """A row as prs-ui builds it: the match rate a percentage, the percentile a text."""
    return {"pgs_id": "PGS000020", "percentile": "63.2", "percentile_reliable": True, "percentile_caveat": "",
            "match_rate": round(share * 100, 1), "variants_matched": round(share * 1000), "variants_total": 1000,
            "score": 2.35, "z_score": 0.4, "all_population_percentiles": {"EUR": 63.2}}


def _sample(tmp_path: Path, record: dict | None) -> str:
    parquet = tmp_path / "user_vcf_normalized.parquet"
    parquet.write_bytes(b"")
    if record is not None:
        (tmp_path / VCF_FACET_NAME).write_text(json.dumps(record))
    return str(parquet)


@pytest.mark.parametrize("record", [{"input_kind": "chip"}, {"input_kind": "sequencing", "callset_type": "array"}])
def test_a_chip_sample_s_row_has_no_percentile_under_the_bound_and_an_approximate_one_from_it(
        tmp_path: Path, record: dict) -> None:
    path = _sample(tmp_path, record)
    under = _chip_tab_row(_tab_row(CHIP_PERCENTILE_MIN_MATCH - 0.5), path)
    # The percentile is the empty text prs-ui's own row uses for none, so its views format it as they do.
    assert (under["percentile"], under["score"], under["z_score"], under["all_population_percentiles"]) == ("", None, None, None)
    assert under["percentile_reliable"] is False and "genotyping chip" in under["percentile_caveat"]
    assert under["match_rate"] == 40.0 and under["partial_score"] == 2.35
    over = _chip_tab_row(_tab_row(0.93), path)
    assert (over["percentile"], over["score"], over["percentile_reliable"]) == ("63.2", 2.35, False)
    assert over["percentile_caveat"].startswith("Approximate")
    whole = _tab_row(1.0)
    assert _chip_tab_row(whole, path) == whole


@pytest.mark.parametrize("record", [{"input_kind": "sequencing", "callset_type": "wgs"}, None])
def test_any_other_sample_s_row_is_left_as_it_is(tmp_path: Path, record: dict | None) -> None:
    row = _tab_row(0.4)
    assert _chip_tab_row(row, _sample(tmp_path, record)) == row
    assert _chip_tab_row(row, "") == row                       # no sample selected
