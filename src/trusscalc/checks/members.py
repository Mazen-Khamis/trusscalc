"""Find members that name nodes the file does not define."""


def refused_members(data):
    """Return the sorted names of members with an undefined end node.

    Raises ValueError when the file has the wrong shape.
    """
    if not isinstance(data, dict):
        raise ValueError("top level must be an object")
    nodes = data.get("nodes", {})
    members = data.get("members", {})
    if not isinstance(nodes, dict):
        raise ValueError('"nodes" must be an object')
    if not isinstance(members, dict):
        raise ValueError('"members" must be an object')

    refused = []
    for name, ends in members.items():
        if not isinstance(ends, list) or len(ends) != 2:
            raise ValueError("member %s must be a list of two items" % name)
        if any(not isinstance(end, str) or end not in nodes for end in ends):
            refused.append(name)
    return sorted(refused)
