"""Acceptance tests of REQ-0005: trusscalc check <file>."""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", *map(str, args)],
                          capture_output=True, text=True, timeout=60)


def check(path) -> subprocess.CompletedProcess:
    return run("check", path)


def assert_output(path, refused: int, total: str) -> None:
    done = check(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"refused: {refused}\ntotal length: {total}\n"


def assert_refused(done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


@pytest.mark.req("REQ-0005")
def test_triangle():
    assert_output(DATA / "triangle.json", 0, "11.211")


@pytest.mark.req("REQ-0005")
def test_right_angle_truss():
    assert_output(DATA / "right_angle.json", 0, "12.000")


@pytest.mark.req("REQ-0005")
def test_warren_truss():
    assert_output(DATA / "warren.json", 0, "26.422")


@pytest.mark.req("REQ-0005")
def test_a_file_with_refused_members_is_not_an_error():
    # Assumption: both lines are printed and the exit code is 0
    assert_output(DATA / "undefined_node.json", 2, "11.211")


@pytest.mark.req("REQ-0005")
def test_empty_sections_give_zero():
    assert_output(DATA / "empty_sections.json", 0, "0.000")


@pytest.mark.req("REQ-0005")
def test_a_missing_members_section_counts_as_empty():
    # Assumption
    assert_output(DATA / "no_members.json", 0, "0.000")


@pytest.mark.req("REQ-0005")
def test_a_truss_that_is_not_statically_determinate_still_has_a_check():
    assert_output(DATA / "not_determinate.json", 0, "11.211")


@pytest.mark.req("REQ-0005")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(check(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0005")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{ not json", encoding="utf-8")
    assert_refused(check(f))


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("text", [
    "[]",
    '{"nodes": [], "members": {}}',
    '{"nodes": {}, "members": []}',
    '{"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}}',
    '{"nodes": {"A": [0, 0], "B": [1, "x"]}, "members": {"AB": ["A", "B"]}}',
])
def test_a_wrong_shape_is_refused(tmp_path, text):
    # Assumption
    f = tmp_path / "shape.json"
    f.write_text(text, encoding="utf-8")
    assert_refused(check(f))


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("args", [["check"], ["check", "a.json", "b.json"]])
def test_a_wrong_number_of_arguments_gives_the_usage_message(args):
    done = run(*args)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")


@pytest.mark.req("REQ-0005")
def test_the_usage_message_names_all_five_commands():
    done = run()
    assert done.returncode == 2
    for command in ("forces", "reactions", "lengths", "members", "check"):
        assert command in done.stderr
