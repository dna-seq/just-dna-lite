"""The account handle made from a display name (issue 74): never one a store reads as test data."""

import re

import pytest

from just_dna_lite.registry_identity import derive_handle


@pytest.mark.parametrize("name", ["Test", "TEST", "_test_", "test-lab", "Test_Lab", "test--x", "test-" + "a" * 60])
def test_a_name_that_reads_as_test_data_gives_a_handle_without_that_prefix(name: str) -> None:
    handle = derive_handle(name)
    assert not handle.startswith("test-")
    assert handle.startswith("user-test-")
    assert re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])", handle)


@pytest.mark.parametrize(("name", "first_part"), [
    ("Test Person", "testperson"), ("TEST 1", "test1"), ("Tester", "tester"), ("my_test", "my-test"),
    ("Contest-Lab", "contest-lab"), ("___", "user"),
])
def test_any_other_name_keeps_its_own_first_part(name: str, first_part: str) -> None:
    assert re.fullmatch(re.escape(first_part) + r"-[0-9a-f]{6}", derive_handle(name))
