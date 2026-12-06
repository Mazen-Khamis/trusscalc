"""Acceptance tests of REQ-0003, written by the owner.

The trusses are those of REQ-0001. The expected lengths are the distances between
the two nodes of each member, worked out by hand; in metres, with three decimals.
"""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"
TOLERANCE = 0.0005  # m; the output has three decimals


def lengths(path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", "lengths", str(path)],
                          capture_output=True, text=True, timeout=60)


def assert_lengths(name: str, expected: list[tuple[str, float]]) -> None:
    done = lengths(DATA / f"{name}.json")
    assert done.returncode == 0, done.stderr
    rows = [line.split(" ") for line in done.stdout.splitlines()]
    assert [member for member, _ in rows] == [m for m, _ in expected], "one line per member, in the order of the file"
    for (member, value), (_, want) in zip(rows, expected):
        assert float(value) == pytest.approx(want, abs=TOLERANCE), member


def test_triangle():
    # AB from (0,0) to (4,0); AC and BC have the length sqrt(2^2 + 3^2) = 3.6056
    assert_lengths("triangle", [("AB", 4.0), ("AC", 3.606), ("BC", 3.606)])


def test_right_angle_truss():
    # a 3-4-5 triangle
    assert_lengths("right_angle", [("AB", 3.0), ("AC", 4.0), ("BC", 5.0)])


def test_warren_truss():
    assert_lengths("warren", [("AB", 4.0), ("BC", 4.0), ("AD", 3.606), ("BD", 3.606), ("BE", 3.606),
                              ("CE", 3.606), ("DE", 4.0)])


def test_a_truss_that_is_not_statically_determinate_still_has_lengths():
    done = lengths(DATA / "not_determinate.json")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() != ""


def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    done = lengths(tmp_path / "missing.json")
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    assert "usage" not in done.stderr.lower()


def test_the_output_has_three_decimals():
    done = lengths(DATA / "triangle.json")
    assert done.stdout.splitlines() == ["AB 4.000", "AC 3.606", "BC 3.606"]
