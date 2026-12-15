"""Acceptance tests of REQ-0005: total_length in the package trusscalc.totals.

The data are written in the tests, so that this file shares no file with the tests of the
package trusscalc.checks. The expected values are worked out by hand, in metres.
"""

import pytest

from trusscalc.totals import total_length

TRIANGLE = {
    "nodes": {"A": [0, 0], "B": [4, 0], "C": [2, 3]},
    "members": {"AB": ["A", "B"], "AC": ["A", "C"], "BC": ["B", "C"]},
}
RIGHT_ANGLE = {
    "nodes": {"A": [0, 0], "B": [3, 0], "C": [0, 4]},
    "members": {"AB": ["A", "B"], "AC": ["A", "C"], "BC": ["B", "C"]},
}
WARREN = {
    "nodes": {"A": [0, 0], "B": [4, 0], "C": [8, 0], "D": [2, 3], "E": [6, 3]},
    "members": {
        "AB": ["A", "B"], "BC": ["B", "C"], "AD": ["A", "D"], "BD": ["B", "D"],
        "BE": ["B", "E"], "CE": ["C", "E"], "DE": ["D", "E"],
    },
}


@pytest.mark.req("REQ-0005")
def test_triangle():
    # 4 + 2 * sqrt(13) = 11.2111
    assert total_length(TRIANGLE) == pytest.approx(11.211, abs=1e-9)


@pytest.mark.req("REQ-0005")
def test_right_angle_truss():
    # 3 + 4 + 5
    assert total_length(RIGHT_ANGLE) == pytest.approx(12.0, abs=1e-9)


@pytest.mark.req("REQ-0005")
def test_warren_truss():
    # 4 + 4 + 4 + 4 * sqrt(13) = 26.4222
    assert total_length(WARREN) == pytest.approx(26.422, abs=1e-9)


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("data", [TRIANGLE, RIGHT_ANGLE, WARREN])
def test_the_result_is_rounded_to_three_decimals(data):
    total = total_length(data)
    assert isinstance(total, float)
    assert total == round(total, 3)


@pytest.mark.req("REQ-0005")
def test_the_sum_is_rounded_not_the_lengths():
    # three-decimal lengths would sum to 11.212 for the triangle and 26.424 for the Warren truss
    assert total_length(TRIANGLE) != pytest.approx(11.212, abs=1e-4)
    assert total_length(WARREN) != pytest.approx(26.424, abs=1e-4)


@pytest.mark.req("REQ-0005")
def test_a_member_with_an_unknown_node_is_skipped():
    # Assumption
    data = {
        "nodes": {"A": [0, 0], "B": [3, 4]},
        "members": {"AB": ["A", "B"], "AX": ["A", "X"], "XY": ["X", "Y"], "A1": ["A", 1]},
    }
    assert total_length(data) == pytest.approx(5.0, abs=1e-9)


@pytest.mark.req("REQ-0005")
def test_no_members_gives_zero():
    # Assumption
    for data in ({"nodes": {"A": [0, 0]}, "members": {}}, {"nodes": {}, "members": {}}, {}, {"nodes": {"A": [0, 0]}}):
        total = total_length(data)
        assert isinstance(total, float)
        assert total == 0.0


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("data", [
    [],
    "text",
    3,
    None,
    {"nodes": [], "members": {}},
    {"nodes": {}, "members": []},
    {"nodes": 3, "members": {}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": ["A"]}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": ["A", "A", "A"]}},
    {"nodes": {"A": [0, 0]}, "members": {"AB": "AA"}},
])
def test_a_wrong_shape_raises_value_error(data):
    # Assumption
    with pytest.raises(ValueError):
        total_length(data)


@pytest.mark.req("REQ-0005")
@pytest.mark.parametrize("xy", [
    [0],
    [0, 0, 0],
    "ab",
    [0, "1"],
    [0, None],
    [0, float("inf")],
    [0, float("nan")],
])
def test_bad_coordinates_of_a_used_node_raise_value_error(xy):
    # Assumption
    data = {"nodes": {"A": [0, 0], "B": xy}, "members": {"AB": ["A", "B"]}}
    with pytest.raises(ValueError):
        total_length(data)
