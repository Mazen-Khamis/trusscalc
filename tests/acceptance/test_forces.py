"""Acceptance tests of REQ-0001, written by the owner.

Every truss here is synthetic. The expected forces are worked out by hand with
the method of joints and checked against an independent numerical solution;
tension is positive, in newtons.
"""

import math
import subprocess
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"
TOLERANCE = 0.5  # N; the output has one decimal


def forces(name: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "trusscalc", "forces", str(DATA / f"{name}.json")],
                          capture_output=True, text=True, timeout=60)


def parsed(stdout: str) -> list[tuple[str, float]]:
    rows = []
    for line in stdout.splitlines():
        name, value = line.split(" ")
        rows.append((name, float(value)))
    return rows


def assert_forces(name: str, expected: dict[str, float]) -> None:
    done = forces(name)
    assert done.returncode == 0, done.stderr
    rows = parsed(done.stdout)
    assert [member for member, _ in rows] == list(expected), "one line per member, in the order of the file"
    for member, value in rows:
        assert value == pytest.approx(expected[member], abs=TOLERANCE), member


def test_triangle_under_a_vertical_load():
    assert_forces("triangle", {
        "AB": 10000 / 3,                      # 3333.3, tension
        "AC": -5000 * math.sqrt(13) / 3,      # -6009.3, compression
        "BC": -5000 * math.sqrt(13) / 3,
    })


def test_right_angle_truss_under_a_horizontal_load():
    assert_forces("right_angle", {
        "AB": 6000.0,
        "AC": 8000.0,
        "BC": -10000.0,
    })


def test_warren_truss_with_a_load_in_the_middle():
    diagonal = 6000 * math.sqrt(13) / 3       # 7211.1
    assert_forces("warren", {
        "AB": 4000.0,
        "BC": 4000.0,
        "AD": -diagonal,
        "BD": diagonal,
        "BE": diagonal,
        "CE": -diagonal,
        "DE": -8000.0,
    })


def test_a_truss_that_is_not_statically_determinate_is_refused():
    done = forces("not_determinate")
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.startswith("error:")


def test_the_output_has_one_decimal():
    done = forces("right_angle")
    assert done.stdout.splitlines() == ["AB 6000.0", "AC 8000.0", "BC -10000.0"]
