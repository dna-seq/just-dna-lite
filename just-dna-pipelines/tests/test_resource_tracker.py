"""resource_tracker's "Peak RAM" is the largest resident set while the block ran, not the larger of its two ends."""

import os
import time

import psutil

from just_dna_pipelines.runtime import RSS_SAMPLE_INTERVAL_SEC, process_high_water_bytes, resource_tracker

MB = 1024 * 1024


def _rss() -> int:
    return psutil.Process(os.getpid()).memory_info().rss


def _touch(n_bytes: int) -> bytes:
    """n_bytes written byte by byte, so every page is resident (a bare bytearray maps zero pages lazily)."""
    return b"\x01" * n_bytes


def test_a_new_record_set_inside_the_block_is_its_peak() -> None:
    high_water = process_high_water_bytes() or 0
    size = max(400 * MB, high_water - _rss() + 200 * MB)
    with resource_tracker("spike") as data:
        start = data["start_mem"]
        block = _touch(size)
        del block
    report = data["report"]
    assert report.end_mem < start + size / 2, "the allocation must be gone by the end for this test to mean anything"
    assert report.peak_memory_mb * MB >= start + 0.9 * size


def test_a_spike_below_the_process_record_is_sampled_and_the_older_record_not_claimed() -> None:
    record = _touch(600 * MB)
    del record
    high_water_before = process_high_water_bytes()
    spike = 150 * MB
    with resource_tracker("sampled") as data:
        start = data["start_mem"]
        block = _touch(spike)
        time.sleep(RSS_SAMPLE_INTERVAL_SEC * 5)
        del block
    report = data["report"]
    if high_water_before is not None:
        assert process_high_water_bytes() == high_water_before, "the block must stay under the process record"
    assert report.peak_memory_mb * MB >= start + 0.8 * spike
    assert report.peak_memory_mb * MB < start + spike + 300 * MB


def test_an_idle_block_reports_about_its_own_resident_set() -> None:
    record = _touch(500 * MB)
    del record
    with resource_tracker("idle") as data:
        pass
    report = data["report"]
    assert report.peak_memory_mb * MB < max(report.start_mem, report.end_mem) + 100 * MB


def test_the_high_water_mark_is_at_least_the_current_resident_set() -> None:
    high_water = process_high_water_bytes()
    if high_water is not None:
        assert high_water >= _rss() * 0.99
