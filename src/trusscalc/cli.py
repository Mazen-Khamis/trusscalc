"""Command line interface for trusscalc."""

import json
import math
import sys

from .checks import refused_members
from .totals import total_length


class TrussError(Exception):
    pass


def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise TrussError("%s must be a finite number" % what)
    return float(v)


def _pair(v, what):
    if not isinstance(v, list) or len(v) != 2:
        raise TrussError("%s must be a list of two items" % what)
    return v


def solve(data):
    """Return list of (member name, force) in file order."""
    return solve_all(data)[0]


def solve_all(data):
    """Return (member forces, reactions) from one solution of the system.

    Member forces: list of (member name, force). Reactions: list of
    (node, direction, force the support exerts on the truss)."""
    if not isinstance(data, dict):
        raise TrussError("top level must be a JSON object")
    sections = {}
    for key in ("nodes", "members", "supports", "loads"):
        sec = data.get(key, {})
        if not isinstance(sec, dict):
            raise TrussError('"%s" must be an object' % key)
        sections[key] = sec
    nodes, members = sections["nodes"], sections["members"]
    supports, loads = sections["supports"], sections["loads"]

    names = list(nodes)
    index = {n: i for i, n in enumerate(names)}
    coords = {}
    for n, xy in nodes.items():
        xy = _pair(xy, 'node "%s"' % n)
        coords[n] = (_num(xy[0], "coordinate"), _num(xy[1], "coordinate"))

    mem = []
    for m, ends in members.items():
        ends = _pair(ends, 'member "%s"' % m)
        for e in ends:
            if not isinstance(e, str) or e not in index:
                raise TrussError('member "%s" names unknown node %s' % (m, json.dumps(e)))
        mem.append((m, ends[0], ends[1]))

    reactions = []  # (node, direction)
    for n, dirs in supports.items():
        if n not in index:
            raise TrussError('support names unknown node "%s"' % n)
        if not isinstance(dirs, list):
            raise TrussError('support "%s" must be a list' % n)
        for d in dirs:
            if d not in ("x", "y"):
                raise TrussError('support "%s": direction must be "x" or "y"' % n)
            reactions.append((n, d))

    load_vec = {}
    for n, f in loads.items():
        if n not in index:
            raise TrussError('load names unknown node "%s"' % n)
        f = _pair(f, 'load "%s"' % n)
        load_vec[n] = (_num(f[0], "load"), _num(f[1], "load"))

    nn = len(names)
    nunk = len(mem) + len(reactions)
    if nunk != 2 * nn:
        raise TrussError(
            "members + fixed directions (%d) must equal twice the number of nodes (%d)"
            % (nunk, 2 * nn)
        )

    a = [[0.0] * nunk + [0.0] for _ in range(nunk)]
    for j, (m, p, q) in enumerate(mem):
        dx = coords[q][0] - coords[p][0]
        dy = coords[q][1] - coords[p][1]
        length = math.hypot(dx, dy)
        if length == 0:
            raise TrussError('member "%s" has zero length' % m)
        ux, uy = dx / length, dy / length
        # tension pulls p toward q and q toward p
        a[2 * index[p]][j] += ux
        a[2 * index[p] + 1][j] += uy
        a[2 * index[q]][j] -= ux
        a[2 * index[q] + 1][j] -= uy
    for k, (n, d) in enumerate(reactions):
        a[2 * index[n] + (0 if d == "x" else 1)][len(mem) + k] += 1.0
    for n, (fx, fy) in load_vec.items():
        a[2 * index[n]][nunk] -= fx
        a[2 * index[n] + 1][nunk] -= fy

    x = gauss(a, nunk)
    forces = [(m, x[j]) for j, (m, _, _) in enumerate(mem)]
    reacts = [(n, d, x[len(mem) + k]) for k, (n, d) in enumerate(reactions)]
    return forces, reacts


def gauss(a, n):
    """Gaussian elimination with partial pivoting on augmented matrix a."""
    scale = max((abs(v) for row in a for v in row[:n]), default=0.0)
    tol = 1e-10 * (scale if scale > 0 else 1.0)
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) <= tol:
            raise TrussError("system is singular")
        a[c], a[p] = a[p], a[c]
        for r in range(c + 1, n):
            f = a[r][c] / a[c][c]
            if f:
                for k in range(c, n + 1):
                    a[r][k] -= f * a[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = a[r][n] - sum(a[r][k] * x[k] for k in range(r + 1, n))
        x[r] = s / a[r][r]
    if not all(math.isfinite(v) for v in x):
        raise TrussError("system is singular")
    return x


def lengths(data):
    """Return list of (member name, length) in file order."""
    if not isinstance(data, dict):
        raise TrussError("top level must be a JSON object")
    nodes = data.get("nodes", {})
    members = data.get("members", {})
    for key, sec in (("nodes", nodes), ("members", members)):
        if not isinstance(sec, dict):
            raise TrussError('"%s" must be an object' % key)
    coords = {}
    for n, xy in nodes.items():
        xy = _pair(xy, 'node "%s"' % n)
        coords[n] = (_num(xy[0], "coordinate"), _num(xy[1], "coordinate"))
    result = []
    for m, ends in members.items():
        ends = _pair(ends, 'member "%s"' % m)
        for e in ends:
            if not isinstance(e, str) or e not in coords:
                raise TrussError('member "%s" names unknown node %s' % (m, json.dumps(e)))
        p, q = coords[ends[0]], coords[ends[1]]
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        if not math.isfinite(d):
            raise TrussError('member "%s" has non-finite length' % m)
        result.append((m, d))
    return result


def count(data):
    """Return (number of nodes, number of members); both sections required."""
    if not isinstance(data, dict):
        raise TrussError("top level must be a JSON object")
    result = []
    for key in ("nodes", "members"):
        if key not in data:
            raise TrussError('missing "%s" section' % key)
        if not isinstance(data[key], dict):
            raise TrussError('"%s" must be an object' % key)
        result.append(len(data[key]))
    return tuple(result)


def summary(data):
    """Return (nodes, members, supports, loads) entry counts."""
    if not isinstance(data, dict):
        raise TrussError("top level must be a JSON object")
    secs = {}
    for key in ("nodes", "members", "supports", "loads"):
        sec = data.get(key, {})
        if not isinstance(sec, dict):
            raise TrussError('"%s" must be an object' % key)
        secs[key] = sec
    for n, dirs in secs["supports"].items():
        if not isinstance(dirs, list):
            raise TrussError('support "%s" must be a list' % n)
    for n, f in secs["loads"].items():
        _pair(f, 'load "%s"' % n)
    return tuple(len(secs[k]) for k in ("nodes", "members", "supports", "loads"))


def _fmt(v):
    s = "{:.1f}".format(v)
    return "0.0" if s == "-0.0" else s


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    argv = list(argv)
    if len(argv) != 2 or argv[0] not in (
        "forces", "reactions", "lengths", "members", "check", "extremes", "longest",
        "shortest", "summary", "total-length",
    ):
        print(
            "error: usage: trusscalc forces <file> | trusscalc reactions <file>"
            " | trusscalc lengths <file> | trusscalc members <file>"
            " | trusscalc check <file> | trusscalc extremes <file>"
            " | trusscalc longest <file> | trusscalc shortest <file>"
            " | trusscalc summary <file> | trusscalc total-length <file>",
            file=sys.stderr,
        )
        return 2
    try:
        try:
            with open(argv[1], "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            raise TrussError("cannot read %s: %s" % (argv[1], e))
        if argv[0] == "check":
            try:
                refused = refused_members(data)
                total = total_length(data)
            except ValueError as e:
                raise TrussError(str(e))
        elif argv[0] in ("lengths", "longest", "shortest", "total-length"):
            lens = lengths(data)
        elif argv[0] == "members":
            cnt = count(data)
        elif argv[0] == "summary":
            summ = summary(data)
        else:
            forces, reacts = solve_all(data)
    except TrussError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if argv[0] == "check":
        out = "refused: %d\ntotal length: %s\n" % (len(refused), "{:.3f}".format(total))
    elif argv[0] == "members":
        out = "nodes: %d\nmembers: %d\n" % cnt
    elif argv[0] == "summary":
        out = "nodes: %d\nmembers: %d\nsupports: %d\nloads: %d\n" % summ
    elif argv[0] == "lengths":
        out = "".join("%s %s\n" % (m, "{:.3f}".format(d)) for m, d in lens)
    elif argv[0] == "total-length":
        out = "{:.3f}\n".format(sum((d for _, d in lens), 0.0))
    elif argv[0] == "longest":
        best = None
        for m, d in lens:
            r = round(d, 3)
            if best is None or r > best[1]:
                best = (m, r)
        out = "none\n" if best is None else "%s %s\n" % (best[0], "{:.3f}".format(best[1]))
    elif argv[0] == "shortest":
        best = None
        for m, d in lens:
            r = round(d, 3)
            if best is None or r < best[1]:
                best = (m, r)
        out = "none\n" if best is None else "%s %s\n" % (best[0], "{:.3f}".format(best[1]))
    elif argv[0] == "forces":
        out = "".join("%s %s\n" % (m, _fmt(f)) for m, f in forces)
    elif argv[0] == "extremes":
        rounded = [(m, round(f, 1)) for m, f in forces]
        tens = None
        comp = None
        for m, f in rounded:
            if f > 0 and (tens is None or f > tens[1]):
                tens = (m, f)
            if f < 0 and (comp is None or f < comp[1]):
                comp = (m, f)
        out = "tension: %s\ncompression: %s\n" % (
            "none" if tens is None else "%s %s" % (tens[0], _fmt(tens[1])),
            "none" if comp is None else "%s %s" % (comp[0], _fmt(comp[1])),
        )
    else:
        out = "".join("%s %s %s\n" % (n, d, _fmt(f)) for n, d, f in reacts)
    sys.stdout.write(out)
    return 0
