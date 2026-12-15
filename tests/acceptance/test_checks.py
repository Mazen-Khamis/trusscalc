"""Acceptance tests of REQ-0005: refused_members in the package trusscalc.checks."""

import json
from pathlib import Path

import pytest

from trusscalc.checks import refused_members

DATA = Path(__file__).parent / "data"


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("name", ["triangle.json", "right_angle.json", "warren.json"])
def test_a_file_with_all_ends_defined_has_no_refused_members(name):
    assert refused_members(load(name)) == []


@pytest.mark.req("REQ-0005")
def test_members_with_an_undefined_node_are_listed_sorted():
    # in the file ZD comes before DE; the result is sorted
    assert refused_members(load("undefined_node.json")) == ["DE", "ZD"]


@pytest.mark.req("REQ-0005")
def test_a_member_with_two_undefined_ends_is_listed_once():
    data = {"nodes": {"A": [0, 0]}, "members": {"XY": ["X", "Y"]}}
    assert refused_members(data) == ["XY"]


@pytest.mark.req("REQ-0005")
def test_an_end_that_is_not_a_string_is_undefined():
    data = {"nodes": {"A": [0, 0], "B": [1, 0]}, "members": {"AB": ["A", "B"], "A1": ["A", 1], "N0": [None, "B"]}}
    assert refused_members(data) == ["A1", "N0"]


@pytest.mark.req("REQ-0005")
def test_the_result_is_a_list():
    assert isinstance(refused_members(load("undefined_node.json")), list)


@pytest.mark.req("REQ-0005")
def test_a_missing_nodes_section_counts_as_empty():
    # Assumption: every end is then undefined
    assert refused_members({"members": {"AB": ["A", "B"]}}) == ["AB"]


@pytest.mark.req("REQ-0005")
def test_a_missing_members_section_counts_as_empty():
    # Assumption
    assert refused_members({"nodes": {"A": [0, 0]}}) == []
    assert refused_members({}) == []


@pytest.mark.req("REQ-0005")
def test_the_coordinates_are_not_checked():
    # Assumption
    data = {"nodes": {"A": "odd"}, "members": {"AA": ["A", "A"]}}
    assert refused_members(data) == []


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("data", [
    [],
    "text",
    3,
    None,
    {"nodes": [], "members": {}},
    {"nodes": {}, "members": []},
    {"nodes": 3, "members": {}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": ["A", "A", "A"]}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": "AA"}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": {"A": "A"}}},
])
def test_a_wrong_shape_raises_value_error(data):
    with pytest.raises(ValueError):
        refused_members(data)
