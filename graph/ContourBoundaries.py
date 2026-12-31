"""Ordered pairs of paths on a fixed, proper layered graph."""
from collections import defaultdict
from itertools import pairwise


def ordered_pair(rows, adj):
    """Minimize total missed vertices, then the maximum misses in any layer."""
    source, = rows[0]
    sink, = rows[-1]
    states = {(source, source): (0, 0)}
    trace = []
    for k, row in enumerate(rows[1:], 1):
        pos = {u: i for i, u in enumerate(row)}
        links = {u: sorted((v for v in adj.get(u, ()) if v in pos), key=pos.get)
                 for u in rows[k-1]}
        previous, costs = {}, {}
        for (a, b), (total, peak) in states.items():
            for left in links[a]:
                for right in links[b]:
                    if k < len(rows)-1 and pos[left] >= pos[right]:
                        continue
                    missed = pos[left] + len(row) - 1 - pos[right]
                    score = total + missed, max(peak, missed)
                    key = left, right
                    if key not in costs or score < costs[key]:
                        costs[key] = score
                        previous[key] = a, b
        if not costs:
            return None, None, [], []
        states = costs
        trace.append(previous)
    path = [(sink, sink)]
    for previous in reversed(trace):
        path.append(previous[path[-1]])
    left, right = zip(*reversed(path))
    return (*states[sink, sink], list(left), list(right))


def boundaries(groups, forest, layers, paths):
    """Analyze in forest order. Only strict contours own nodes and segments."""
    rank = {u: i for i, row in enumerate(layers) for u in row}
    segments = defaultdict(list)
    for key, chain in paths.items():
        for a, b in pairwise(chain):
            if rank[b] != rank[a] + 1:
                raise ValueError(f"分支 {key} 未逐层展开")
            segments[a, b].append(key)

    def keys(path):
        return list(dict.fromkeys(e for step in pairwise(path) for e in segments[step]))

    reports = {}
    for name in sorted(forest, key=lambda key: forest[key]["level"]):
        r = groups[name]
        adj, members = defaultdict(set), set()
        for e in r.branches:
            members.update(paths[e])
            for a, b in pairwise(paths[e]):
                adj[a].add(b)
        start = rank[r.start]
        rows, holes = [], []
        for k in range(start, rank[r.end]+1):
            row = [u for u in layers[k] if u in members]
            if not row:
                raise ValueError(f"子网 {name} 第 {k+1} 层缺少节点")
            if layers[k].index(row[-1]) - layers[k].index(row[0]) + 1 > len(row):
                holes.append(k+1)
            rows.append(row)
        cost, peak, left, right = ordered_pair(rows, adj)
        parent = forest[name]["parent"]
        while parent and reports[parent]["cost"] != 0:
            parent = forest[parent]["parent"]
        inherited, anchors = {}, {}
        sides = {"left": keys(left), "right": keys(right)}
        if cost == 0:
            # An ineligible intermediate region must not hide an outer owner.
            ancestor = parent
            while ancestor:
                outer = reports[ancestor]
                for side in sides:
                    for key in set(sides[side]).intersection(outer["left"] + outer["right"]):
                        inherited[key] = ancestor
                for v in set(left + right).intersection(outer["nodes"]):
                    anchors[v] = ancestor
                ancestor = outer["parent"]
        active = [side for side, ids in sides.items()
                  if cost == 0 and any(e not in inherited for e in ids)]
        reports[name] = dict(cost=cost, peak=peak, holes=holes, parent=parent,
                             nodes=list(dict.fromkeys(left + right)), left_path=left, right_path=right,
                             inherited=inherited, anchors=anchors, active=active, **sides)
    return reports


def shared_arc_conflicts(reports):
    """A shared segment forces the same control circle until a real junction."""
    previous = []
    for name, row in reports.items():
        if row["cost"] != 0:
            continue
        for side in ("left", "right"):
            path = row[side + "_path"]
            for other, label, track, steps in previous:
                shared = [edge for edge in pairwise(path) if edge in steps]
                if not shared:
                    continue
                a, b = shared[0]
                offset = track.index(a) - path.index(a)
                aligned = list(zip(path[max(0, -offset):], track[max(0, offset):]))
                different = next(((u, v) for u, v in aligned if u != v), None)
                if different is None:
                    continue
                cuts = [u for i, (u, v) in enumerate(aligned)
                        if u == v and isinstance(u, int)
                        and any(x != y for x, y in aligned[max(0, i-1):i+2])
                        and any(u in edge for edge in shared)]
                yield (name, side, other, label, a, b, *different, cuts,
                       len(shared), len(set(path).intersection(track)))
            previous.append((name, side, path, set(pairwise(path))))
