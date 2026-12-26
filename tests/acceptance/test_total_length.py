"""Acceptance tests of REQ-0008: trusscalc total-length <file>.

Expected values are the sums of the hand-worked lengths in test_lengths.py:
triangle 4 + 2 * sqrt(13) = 11.2111, right-angled truss 3 + 4 + 5 = 12,
Warren truss 3 * 4 + 4 * sqrt(13) = 26.4222. The sum is rounded once, at the end.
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


def total_length(path) -> subprocess.CompletedProcess:
    return run("total-length", path)


def assert_output(path, line: str) -> None:
    done = total_length(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == line + "\n"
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
    assert_output(DATA / "triangle.json", "11.211")


@pytest.mark.req("REQ-0008")
def test_right_angle_truss():
    assert_output(DATA / "right_angle.json", "12.000")


@pytest.mark.req("REQ-0008")
def test_warren_truss():
    assert_output(DATA / "warren.json", "26.422")


@pytest.mark.req("REQ-0008")
def test_the_sum_is_rounded_once_and_not_from_rounded_lengths(tmp_path):
    # each member is 0.0006 m and prints as 0.001 in lengths; the sum 0.0012 prints 0.001
    f = write(tmp_path, {
        "nodes": {"A": [0, 0], "B": [0.0006, 0]},
        "members": {"X": ["A", "B"], "Y": ["A", "B"]},
    })
    assert run("lengths", f).stdout == "X 0.001\nY 0.001\n"
    assert_output(f, "0.001")


@pytest.mark.req("REQ-0008")
def test_a_truss_that_is_not_statically_determinate_is_accepted():
    # 4 + sqrt(13) + sqrt(13) = 11.211
    assert_output(DATA / "not_determinate.json", "11.211")


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("name", ["empty_sections", "no_members"])
def test_a_file_without_members_that_lengths_accepts_prints_zero(name):
    assert run("lengths", DATA / f"{name}.json").returncode == 0
    assert_output(DATA / f"{name}.json", "0.000")


@pytest.mark.req("REQ-0008")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(total_length(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0008")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    assert_refused(total_length(write(tmp_path, "{ not json")))


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("text", [
    "[]",
    '{"nodes": [], "members": {}}',
    '{"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}}',
    '{"nodes": {"A": [0, "x"], "B": [1, 0]}, "members": {"AB": ["A", "B"]}}',
])
def test_a_wrong_shape_or_a_non_numeric_coordinate_is_refused(tmp_path, text):
    f = write(tmp_path, text)
    assert_refused(run("lengths", f))
    assert_refused(total_length(f))


@pytest.mark.req("REQ-0008")
def test_a_member_with_an_unknown_node_is_refused_and_not_skipped():
    assert_refused(run("lengths", DATA / "undefined_node.json"))
    assert_refused(total_length(DATA / "undefined_node.json"))


@pytest.mark.req("REQ-0008")
@pytest.mark.parametrize("args", [["total-length"], ["total-length", "a.json", "b.json"]])
def test_a_wrong_number_of_arguments_gives_the_usage_message(args):
    done = run(*args)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" in done.stderr.lower()


@pytest.mark.req("REQ-0008")
def test_the_usage_message_names_the_ten_commands():
    done = run()
    assert done.returncode == 2
    assert done.stdout == ""
    for command in ("forces", "reactions", "lengths", "members", "check", "extremes",
                    "longest", "shortest", "summary", "total-length"):
        assert command in done.stderr
