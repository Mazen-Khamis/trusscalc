"""Acceptance tests of REQ-0002, written by the owner.

The trusses are those of REQ-0001. The expected reactions are worked out by hand
from the equilibrium of the whole truss and checked against an independent
numerical solution; a reaction is positive in the direction of its axis, in newtons.
"""

import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"
TOLERANCE = 0.5  # N; the output has one decimal


def reactions(name: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", "reactions", str(DATA / f"{name}.json")],
                          capture_output=True, text=True, timeout=60)


def assert_reactions(name: str, expected: list[tuple[str, str, float]]) -> None:
    done = reactions(name)
    assert done.returncode == 0, done.stderr
    rows = [line.split(" ") for line in done.stdout.splitlines()]
    assert [(node, direction) for node, direction, _ in rows] == [(n, d) for n, d, _ in expected], \
        "one line per fixed direction, in the order of the file"
    for (node, direction, value), (_, _, want) in zip(rows, expected):
        assert float(value) == pytest.approx(want, abs=TOLERANCE), f"{node} {direction}"


def test_triangle_under_a_vertical_load():
    # symmetric: each support carries half of the 10 kN; no horizontal load, so no horizontal reaction
    assert_reactions("triangle", [("A", "x", 0.0), ("A", "y", 5000.0), ("B", "y", 5000.0)])


def test_right_angle_truss_under_a_horizontal_load():
    # sum Fx: Ax + 6000 = 0; moment about A: 3 By - 4 * 6000 = 0; sum Fy: Ay + By = 0
    assert_reactions("right_angle", [("A", "x", -6000.0), ("A", "y", -8000.0), ("B", "y", 8000.0)])


def test_warren_truss_with_a_load_in_the_middle():
    assert_reactions("warren", [("A", "x", 0.0), ("A", "y", 6000.0), ("C", "y", 6000.0)])


def test_a_truss_that_is_not_statically_determinate_is_refused():
    done = reactions("not_determinate")
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")
    # refused because of the truss, not because the command is unknown
    assert "usage" not in done.stderr.lower()


def test_the_output_has_one_decimal():
    done = reactions("triangle")
    assert done.stdout.splitlines() == ["A x 0.0", "A y 5000.0", "B y 5000.0"]
