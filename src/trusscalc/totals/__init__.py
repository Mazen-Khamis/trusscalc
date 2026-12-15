"""Totals over a truss description."""

import math

__all__ = ["total_length"]


def _coords(name, value):
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(
            isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c)
            for c in value
        )
    ):
        raise ValueError('node "%s" must have two finite numbers as coordinates' % name)
    return float(value[0]), float(value[1])


def total_length(data):
    """Return the sum of the member lengths of a truss, rounded to 3 decimals."""
    if not isinstance(data, dict):
        raise ValueError("top level must be a JSON object")
    nodes = data.get("nodes", {})
    members = data.get("members", {})
    for key, sec in (("nodes", nodes), ("members", members)):
        if not isinstance(sec, dict):
            raise ValueError('"%s" must be an object' % key)

    # Validate member shapes first, so errors do not depend on node lookups.
    for name, ends in members.items():
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError('member "%s" must be a list of two items' % name)

    total = 0.0
    for ends in members.values():
        if any(not isinstance(e, str) or e not in nodes for e in ends):
            continue
        px, py = _coords(ends[0], nodes[ends[0]])
        qx, qy = _coords(ends[1], nodes[ends[1]])
        total += math.hypot(qx - px, qy - py)
    if not math.isfinite(total):
        raise ValueError("total length is not finite")
    return round(total, 3)
