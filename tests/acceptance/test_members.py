"""Acceptance tests of REQ-0004.

The expected counts are those of the entries of "nodes" and "members" in each data file.
"""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def members(path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", "members", str(path)],
                          capture_output=True, text=True, timeout=60)


def assert_refused(done) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


@pytest.mark.req("REQ-0004")
@pytest.mark.parametrize("name, nodes, count", [
    ("triangle", 3, 3),
    ("right_angle", 3, 3),
    ("warren", 5, 7),
])
def test_counts(name, nodes, count):
    done = members(DATA / f"{name}.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"nodes: {nodes}\nmembers: {count}\n"


@pytest.mark.req("REQ-0004")
def test_a_truss_that_is_not_statically_determinate_still_has_counts():
    done = members(DATA / "not_determinate.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout == "nodes: 3\nmembers: 3\n"


@pytest.mark.req("REQ-0004")
def test_empty_sections_count_as_zero():
    done = members(DATA / "empty_sections.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout == "nodes: 0\nmembers: 0\n"


@pytest.mark.req("REQ-0004")
def test_a_missing_members_section_is_refused():
    assert_refused(members(DATA / "no_members_section.json"))


@pytest.mark.req("REQ-0004")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(members(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0004")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("this is not json", encoding="utf-8")
    assert_refused(members(path))


@pytest.mark.req("REQ-0004")
def test_a_top_level_that_is_not_an_object_is_refused(tmp_path):
    path = tmp_path / "list.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    assert_refused(members(path))


@pytest.mark.req("REQ-0004")
@pytest.mark.parametrize("text", [
    '{"nodes": [], "members": {}}',
    '{"nodes": {}, "members": [1]}',
    '{"members": {}}',
])
def test_a_section_of_the_wrong_shape_is_refused(tmp_path, text):
    path = tmp_path / "shape.json"
    path.write_text(text, encoding="utf-8")
    assert_refused(members(path))


@pytest.mark.req("REQ-0004")
def test_the_usage_message_names_all_four_commands():
    done = subprocess.run([sys.executable, "-m", "trusscalc"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2
    assert done.stdout == ""
    for command in ("forces", "reactions", "lengths", "members"):
        assert command in done.stderr
