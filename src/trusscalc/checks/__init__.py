"""Consistency checks over a truss description."""

__all__ = ["refused_members"]


def refused_members(data):
    """Return the sorted names of members that name an undefined node."""
    if not isinstance(data, dict):
        raise ValueError("top level must be a JSON object")
    nodes = data.get("nodes", {})
    members = data.get("members", {})
    for key, sec in (("nodes", nodes), ("members", members)):
        if not isinstance(sec, dict):
            raise ValueError('"%s" must be an object' % key)

    for name, ends in members.items():
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError('member "%s" must be a list of two items' % name)

    return sorted(
        name
        for name, ends in members.items()
        if any(not isinstance(e, str) or e not in nodes for e in ends)
    )
