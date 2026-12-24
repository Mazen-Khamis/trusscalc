"""Acceptance tests of REQ-0006: trusscalc extremes <file>.

Expected values come from the hand-worked forces in test_forces.py. Ties are
decided on the value rounded to one decimal; the first member in the file wins.
"""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", *map(str, args)],
                          capture_output=True, text=True, timeout=60)


def extremes(path) -> subprocess.CompletedProcess:
    return run("extremes", path)


def assert_output(path, tension: str, compression: str) -> None:
    done = extremes(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"tension: {tension}\ncompression: {compression}\n"


def assert_refused(done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


@pytest.mark.req("REQ-0006")
def test_triangle_tie_goes_to_the_first_member_in_the_file():
    # AC and BC tie in compression; AC comes first
    assert_output(DATA / "triangle.json", "AB 3333.3", "AC -6009.3")


@pytest.mark.req("REQ-0006")
def test_right_angle_truss():
    assert_output(DATA / "right_angle.json", "AC 8000.0", "BC -10000.0")


@pytest.mark.req("REQ-0006")
def test_warren_truss_tie_goes_to_the_first_member_in_the_file():
    # BD and BE tie in tension; BD comes first. DE is the greatest compression.
    assert_output(DATA / "warren.json", "BD 7211.1", "DE -8000.0")


@pytest.mark.req("REQ-0006")
def test_no_member_in_compression():
    assert_output(DATA / "only_tension.json", "AB 5000.0", "none")


@pytest.mark.req("REQ-0006")
def test_no_member_in_tension():
    assert_output(DATA / "only_compression.json", "none", "AB -5000.0")


@pytest.mark.req("REQ-0006")
def test_a_member_without_force_is_in_neither_group():
    assert_output(DATA / "no_load.json", "none", "none")


@pytest.mark.req("REQ-0006")
def test_a_file_without_members_that_forces_accepts():
    # Assumption
    assert_output(DATA / "empty_sections.json", "none", "none")


@pytest.mark.req("REQ-0006")
def test_a_truss_that_is_not_statically_determinate_is_refused():
    assert_refused(extremes(DATA / "not_determinate.json"))


@pytest.mark.req("REQ-0006")
def test_a_file_that_forces_refuses_is_refused_too():
    # nodes but no members and no supports: forces refuses it, so does extremes
    assert_refused(run("forces", DATA / "no_members.json"))
    assert_refused(extremes(DATA / "no_members.json"))


@pytest.mark.req("REQ-0006")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(extremes(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0006")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{ not json", encoding="utf-8")
    assert_refused(extremes(f))


@pytest.mark.req("REQ-0006")
@pytest.mark.parametrize("text", [
    "[]",
    '{"nodes": [], "members": {}}',
    '{"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}}',
])
def test_a_wrong_shape_is_refused(tmp_path, text):
    f = tmp_path / "shape.json"
    f.write_text(text, encoding="utf-8")
    assert_refused(extremes(f))


@pytest.mark.req("REQ-0006")
@pytest.mark.parametrize("args", [["extremes"], ["extremes", "a.json", "b.json"]])
def test_a_wrong_number_of_arguments_gives_the_usage_message(args):
    done = run(*args)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")


@pytest.mark.req("REQ-0006")
def test_the_usage_message_names_all_six_commands():
    done = run()
    assert done.returncode == 2
    for command in ("forces", "reactions", "lengths", "members", "check", "extremes"):
        assert command in done.stderr
