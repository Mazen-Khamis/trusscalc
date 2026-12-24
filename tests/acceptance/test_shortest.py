"""Acceptance tests of REQ-0007: trusscalc shortest <file>.

Expected values come from the hand-worked lengths in test_lengths.py. Lengths are
compared rounded to three decimals; the first member in the file wins a tie.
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


def shortest(path) -> subprocess.CompletedProcess:
    return run("shortest", path)


def assert_output(path, line: str) -> None:
    done = shortest(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == line + "\n"
    assert done.stderr == ""


def assert_refused(done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


@pytest.mark.req("REQ-0007")
def test_triangle_tie_goes_to_the_first_member_in_the_file():
    # AC and BC both have the length 3.606; AC comes first
    assert_output(DATA / "triangle.json", "AC 3.606")


@pytest.mark.req("REQ-0007")
def test_right_angle_truss():
    # a 3-4-5 triangle
    assert_output(DATA / "right_angle.json", "AB 3.000")


@pytest.mark.req("REQ-0007")
def test_warren_truss_tie_goes_to_the_first_member_in_the_file():
    # AD, BD, BE and CE all have the length 3.606; AD comes first
    assert_output(DATA / "warren.json", "AD 3.606")


@pytest.mark.req("REQ-0007")
def test_a_tie_is_decided_on_the_rounded_length(tmp_path):
    # X is 4.0004 m and Y is 4.0000 m; both print as 4.000, so X (first) wins
    f = tmp_path / "close.json"
    f.write_text(json.dumps({
        "nodes": {"A": [0, 0], "B": [4, 0], "D": [4.0004, 0]},
        "members": {"X": ["A", "D"], "Y": ["A", "B"]},
    }), encoding="utf-8")
    assert_output(f, "X 4.000")


@pytest.mark.req("REQ-0007")
def test_a_truss_that_is_not_statically_determinate_is_accepted():
    done = shortest(DATA / "not_determinate.json")
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == 1


@pytest.mark.req("REQ-0007")
@pytest.mark.parametrize("name", ["empty_sections", "no_members"])
def test_a_file_without_members_that_lengths_accepts(name):
    assert run("lengths", DATA / f"{name}.json").returncode == 0
    assert_output(DATA / f"{name}.json", "none")


@pytest.mark.req("REQ-0007")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(shortest(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0007")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{ not json", encoding="utf-8")
    assert_refused(shortest(f))


@pytest.mark.req("REQ-0007")
@pytest.mark.parametrize("text", [
    "[]",
    '{"nodes": [], "members": {}}',
    '{"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}}',
    '{"nodes": {"A": [0, "x"], "B": [1, 0]}, "members": {"AB": ["A", "B"]}}',
])
def test_a_wrong_shape_or_a_non_numeric_coordinate_is_refused(tmp_path, text):
    f = tmp_path / "shape.json"
    f.write_text(text, encoding="utf-8")
    assert_refused(run("lengths", f))
    assert_refused(shortest(f))


@pytest.mark.req("REQ-0007")
def test_a_member_with_an_unknown_node_is_refused():
    assert_refused(run("lengths", DATA / "undefined_node.json"))
    assert_refused(shortest(DATA / "undefined_node.json"))


@pytest.mark.req("REQ-0007")
@pytest.mark.parametrize("args", [["shortest"], ["shortest", "a.json", "b.json"]])
def test_a_wrong_number_of_arguments_gives_the_usage_message(args):
    done = run(*args)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" in done.stderr.lower()


@pytest.mark.req("REQ-0007")
def test_the_usage_message_names_the_eight_commands():
    done = run()
    assert done.returncode == 2
    for command in ("forces", "reactions", "lengths", "members", "check", "extremes",
                    "longest", "shortest"):
        assert command in done.stderr
