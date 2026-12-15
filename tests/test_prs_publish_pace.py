"""A PRS run republishes its table at a pace that leaves the event loop free.

Republishing after every score cost time that grew with the table, on the event loop with the state
locked: a 316-score run over two genomes stopped the demo server answering for 15 s at a time (whale,
2026-12-15). `prs_publish_due` spaces republishes by their own cost.
"""

from __future__ import annotations

import pytest

from webui.state import PRS_PUBLISH_COST_FACTOR, PRS_PUBLISH_MIN_INTERVAL_S, prs_publish_due


def _simulate(n_scores: int, seconds_per_score: float, cost_per_row: float) -> tuple[int, float, float]:
    """Run the loop's clock: a score takes `seconds_per_score` off the loop, a republish of k rows
    blocks it for k * cost_per_row. Returns republishes, blocked seconds and total seconds."""
    now = last_publish = 0.0
    last_cost = blocked = 0.0
    publishes = 0
    for i in range(1, n_scores + 1):
        now += seconds_per_score
        if prs_publish_due(now, last_publish, last_cost, i == n_scores):
            last_cost = i * cost_per_row
            now += last_cost
            blocked += last_cost
            last_publish = now
            publishes += 1
    return publishes, blocked, now


@pytest.mark.parametrize("cost_per_row", [0.0005, 0.005, 0.025])
def test_a_large_run_keeps_the_loop_mostly_free(cost_per_row: float) -> None:
    n = 632
    publishes, blocked, total = _simulate(n, seconds_per_score=0.8, cost_per_row=cost_per_row)
    # Per score, the same run would block for the sum of every table size.
    every_score = cost_per_row * n * (n + 1) / 2
    assert publishes < n
    assert blocked < every_score
    # Each wait is COST_FACTOR times the previous republish, and the table grows a little between them,
    # so the loop is blocked a bit over 1 / (1 + COST_FACTOR) of the time at worst: never a quarter.
    assert blocked / total < 1.25 / (1 + PRS_PUBLISH_COST_FACTOR)


def test_the_last_score_always_publishes() -> None:
    assert prs_publish_due(now=0.0, last_publish=0.0, last_cost=100.0, is_last=True)


def test_a_cheap_table_still_waits_the_minimum_interval() -> None:
    assert not prs_publish_due(now=PRS_PUBLISH_MIN_INTERVAL_S - 0.1, last_publish=0.0, last_cost=0.0, is_last=False)
    assert prs_publish_due(now=PRS_PUBLISH_MIN_INTERVAL_S, last_publish=0.0, last_cost=0.0, is_last=False)
