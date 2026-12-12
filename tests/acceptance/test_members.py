"""Acceptance tests of REQ-0004.

The trusses are those of REQ-0001. The counts are the entries of "nodes" and "members" of each file.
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
@pytest.mark.parametrize("name, nodes, member_count", [
    ("triangle", 3, 3),
    ("right_angle", 3, 3),
    ("warren", 5, 7),
    ("not_determinate", 3, 3),
])
def test_counts(name, nodes, member_count):
    done = members(DATA / f"{name}.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"nodes: {nodes}\nmembers: {member_count}\n"


@pytest.mark.req("REQ-0004")
def test_empty_sections_count_as_zero():
    done = members(DATA / "empty_sections.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout == "nodes: 0\nmembers: 0\n"


@pytest.mark.req("REQ-0004")
def test_a_missing_members_section_is_refused():
    assert_refused(members(DATA / "no_members.json"))


@pytest.mark.req("REQ-0004")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(members(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0004")
@pytest.mark.parametrize("text", [
    "this is not json",
    "[1, 2, 3]",
    '{"nodes": [], "members": {}}',
    '{"nodes": {}, "members": []}',
    '{"members": {}}',
])
def test_a_file_of_the_wrong_shape_is_refused(tmp_path, text):
    path = tmp_path / "bad.json"
    path.write_text(text, encoding="utf-8")
    assert_refused(members(path))


@pytest.mark.req("REQ-0004")
def test_the_content_is_not_checked(tmp_path):
    path = tmp_path / "odd.json"
    path.write_text('{"nodes": {"A": "x"}, "members": {"AB": ["A", "Z"]}}', encoding="utf-8")
    done = members(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "nodes: 1\nmembers: 1\n"


@pytest.mark.req("REQ-0004")
def test_the_usage_message_names_all_four_commands():
    done = subprocess.run([sys.executable, "-m", "trusscalc"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2
    assert done.stderr.startswith("error:")
    for command in ("forces", "reactions", "lengths", "members"):
        assert command in done.stderr


@pytest.mark.req("REQ-0004")
def test_the_other_commands_keep_their_behaviour():
    done = subprocess.run([sys.executable, "-m", "trusscalc", "lengths", str(DATA / "triangle.json")],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["AB 4.000", "AC 3.606", "BC 3.606"]
