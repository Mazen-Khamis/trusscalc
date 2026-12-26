"""Acceptance tests of REQ-0008: trusscalc summary <file>.

The counts are those of the data files: entries of the "nodes", "members", "supports"
and "loads" sections, a missing section counting as 0.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", *map(str, args)],
                          capture_output=True, text=True, timeout=60)


def summary(path) -> subprocess.CompletedProcess:
    return run("summary", path)


def assert_counts(path, nodes, members, supports, loads) -> None:
    done = summary(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (f"nodes: {nodes}\nmembers: {members}\n"
                           f"supports: {supports}\nloads: {loads}\n")
    assert done.stderr == ""


def assert_refused(done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


def write(tmp_path, obj) -> Path:
    f = tmp_path / "truss.json"
    f.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
    return f


@pytest.mark.req("REQ-0008")
def test_triangle():
    assert_counts(DATA / "triangle.json", 3, 3, 2, 1)


@pytest.mark.req("REQ-0008")
def test_warren_truss():
    assert_counts(DATA / "warren.json", 5, 7, 2, 1)


@pytest.mark.req("REQ-0008")
def test_supports_are_counted_by_node_not_by_fixed_direction():
    # A is fixed in x and y, B in y: 2 supported nodes, 3 reactions
    assert_counts(DATA / "right_angle.json", 3, 3, 2, 1)


@pytest.mark.req("REQ-0008")
def test_a_file_without_a_loads_section_has_zero_loads():
    assert_counts(DATA / "no_load.json", 2, 1, 2, 0)


@pytest.mark.req("REQ-0008")
def test_a_truss_that_is_not_statically_determinate_is_accepted():
    assert_counts(DATA / "not_determinate.json", 3, 3, 1, 1)


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("name, counts", [
    ("empty_sections", (0, 0, 0, 0)),
    ("no_members", (2, 0, 0, 0)),
])
def test_empty_and_missing_sections_count_as_zero(name, counts):
    assert_counts(DATA / f"{name}.json", *counts)


@pytest.mark.req("REQ-0008")
def test_an_empty_object_prints_four_zeros(tmp_path):
    assert_counts(write(tmp_path, {}), 0, 0, 0, 0)


@pytest.mark.req("REQ-0008")
def test_a_load_of_zero_still_counts(tmp_path):
    f = write(tmp_path, {
        "nodes": {"A": [0, 0], "B": [1, 0]},
        "members": {"AB": ["A", "B"]},
        "supports": {"A": ["x", "y"], "B": ["y"]},
        "loads": {"A": [0, 0], "B": [0, -5]},
    })
    assert_counts(f, 2, 1, 2, 2)


@pytest.mark.req("REQ-0008")
def test_names_are_not_checked_against_the_nodes(tmp_path):
    f = write(tmp_path, {
        "nodes": {"A": [0, 0]},
        "members": {"AX": ["A", "X"]},
        "supports": {"Y": ["x"]},
        "loads": {"Z": [1, 1]},
    })
    assert_counts(f, 1, 1, 1, 1)
    # lengths refuses this file; summary does not
    assert run("lengths", f).returncode == 2


@pytest.mark.req("REQ-0008")
def test_a_member_with_an_unknown_node_is_accepted():
    assert_counts(DATA / "undefined_node.json", 3, 5, 0, 0)


@pytest.mark.req("REQ-0008")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(summary(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0008")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    assert_refused(summary(write(tmp_path, "{ not json")))


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("text", [
    "[]",
    '"truss"',
    "3",
    '{"nodes": []}',
    '{"members": []}',
    '{"supports": []}',
    '{"loads": []}',
    '{"nodes": {}, "members": {}, "supports": "A", "loads": {}}',
    '{"supports": {"A": "x"}}',
    '{"supports": {"A": {"x": 1}}}',
    '{"loads": {"C": [1]}}',
    '{"loads": {"C": [1, 2, 3]}}',
    '{"loads": {"C": "xy"}}',
])
def test_a_wrong_shape_is_refused(tmp_path, text):
    assert_refused(summary(write(tmp_path, text)))


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("args", [["summary"], ["summary", "a.json", "b.json"]])
def test_a_wrong_number_of_arguments_gives_the_usage_message(args):
    done = run(*args)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" in done.stderr.lower()


@pytest.mark.req("REQ-0008")
def test_the_usage_message_names_the_nine_commands():
    done = run()
    assert done.returncode == 2
    assert done.stdout == ""
    for command in ("forces", "reactions", "lengths", "members", "check", "extremes",
                    "longest", "shortest", "summary"):
        assert command in done.stderr


@pytest.mark.req("REQ-0008")
def test_an_unknown_command_gives_the_usage_message():
    done = run("sumary", DATA / "triangle.json")
    assert done.returncode == 2
    assert done.stdout == ""
    assert "usage" in done.stderr.lower()
