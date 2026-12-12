"""Acceptance tests of REQ-0004: trusscalc members <file>."""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def members(path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", "members", str(path)],
                          capture_output=True, text=True, timeout=60)


def assert_counts(path, nodes: int, mems: int) -> None:
    done = members(path)
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"nodes: {nodes}\nmembers: {mems}\n"


def assert_refused(done: subprocess.CompletedProcess) -> None:
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


@pytest.mark.req("REQ-0004")
def test_triangle():
    assert_counts(DATA / "triangle.json", 3, 3)


@pytest.mark.req("REQ-0004")
def test_right_angle_truss():
    assert_counts(DATA / "right_angle.json", 3, 3)


@pytest.mark.req("REQ-0004")
def test_warren_truss():
    assert_counts(DATA / "warren.json", 5, 7)


@pytest.mark.req("REQ-0004")
def test_a_truss_that_is_not_statically_determinate_still_has_counts():
    assert_counts(DATA / "not_determinate.json", 3, 3)


@pytest.mark.req("REQ-0004")
def test_empty_sections_count_as_zero():
    assert_counts(DATA / "empty_sections.json", 0, 0)


@pytest.mark.req("REQ-0004")
def test_a_missing_members_section_is_refused():
    assert_refused(members(DATA / "no_members.json"))


@pytest.mark.req("REQ-0004")
def test_a_missing_nodes_section_is_refused(tmp_path):
    f = tmp_path / "no_nodes.json"
    f.write_text('{"members": {}}', encoding="utf-8")
    assert_refused(members(f))


@pytest.mark.req("REQ-0004")
def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    assert_refused(members(tmp_path / "missing.json"))


@pytest.mark.req("REQ-0004")
def test_a_file_that_is_not_json_is_refused(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{ not json", encoding="utf-8")
    assert_refused(members(f))


@pytest.mark.req("REQ-0004")
def test_a_top_level_list_is_refused(tmp_path):
    f = tmp_path / "list.json"
    f.write_text("[]", encoding="utf-8")
    assert_refused(members(f))


@pytest.mark.req("REQ-0004")
@pytest.mark.parametrize("text", [
    '{"nodes": [], "members": {}}',
    '{"nodes": {}, "members": []}',
    '{"nodes": 3, "members": {}}',
])
def test_a_section_that_is_not_an_object_is_refused(tmp_path, text):
    f = tmp_path / "shape.json"
    f.write_text(text, encoding="utf-8")
    assert_refused(members(f))


@pytest.mark.req("REQ-0004")
def test_the_content_is_not_checked(tmp_path):
    f = tmp_path / "odd.json"
    f.write_text('{"nodes": {"A": "odd"}, "members": {"AB": ["A", "Z"]}}', encoding="utf-8")
    assert_counts(f, 1, 1)


@pytest.mark.req("REQ-0004")
def test_the_usage_message_names_all_four_commands():
    done = subprocess.run([sys.executable, "-m", "trusscalc"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2
    for command in ("forces", "reactions", "lengths", "members"):
        assert command in done.stderr
