"""Topology-only contour candidates for the V2 layered DAG."""
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Branch:
    key: str
    source: int
    target: int


@dataclass(frozen=True)
class Region:
    start: int
    end: int
    span: int
    interior: tuple
    branches: tuple
    incoming: tuple
    outgoing: tuple
    external: tuple


def find_regions(ranks, branches):
    """Search on real vertices. Subdivision vertices are private to one branch."""
    order = sorted(ranks, key=lambda u: (ranks[u], u))
    pred, succ = defaultdict(list), defaultdict(list)
    edges = []
    for edge in branches:
        a, b = edge.source, edge.target
        if ranks[a] == ranks[b]:
            raise ValueError(f"同层边或自环 {edge.key}")
        if ranks[a] > ranks[b]:
            a, b = b, a
        pred[b].append(a)
        succ[a].append(b)
        edges.append((a, b, edge.key))

    ancestors = {}
    for v in order:
        ancestors[v] = {v}.union(*(ancestors[a] for a in pred[v]))
    descendants = {}
    for u in reversed(order):
        descendants[u] = {u}.union(*(descendants[b] for b in succ[u]))

    for u in order:
        if len(succ[u]) < 2:
            continue
        # In a DAG, the intersection of reachable predecessors' dominators
        # gives all mandatory vertices before v, relative to this start.
        dom = {u: {u}}
        for v in order:
            if v == u or v not in descendants[u]:
                continue
            parents = [a for a in pred[v] if a in dom]
            mandatory = set.intersection(*(dom[a] for a in parents))
            dom[v] = mandatory | {v}
            span = ranks[v] - ranks[u]
            if span < 2 or len(parents) < 2 or mandatory != {u}:
                continue
            region = descendants[u] & ancestors[v]
            if sum(b in region for b in succ[u]) < 2:
                continue
            inside, incoming, outgoing, external = [], [], [], []
            for a, b, key in edges:
                if a in region and b in region:
                    inside.append(key)
                elif b == u:
                    incoming.append(key)
                elif a == v:
                    outgoing.append(key)
                elif a in region or b in region:
                    external.append(key)
            yield Region(u, v, span, tuple(sorted(region - {u, v})), tuple(inside),
                         tuple(incoming), tuple(outgoing), tuple(external))


def region_hierarchy(regions):
    """Return cover relations and pair counts, independent of node coordinates."""
    order = sorted(regions, key=lambda r: (-len(r.branches), r.start, r.end))
    edges = [set(r.branches) for r in order]
    ends = [{r.start, r.end} for r in order]
    nodes = [ends[i].union(r.interior) for i, r in enumerate(order)]
    keys = [f"{r.start}-{r.end}" for r in order]
    result = {key: dict(level=1, parents=[], children=[], overlap=0,
                        endpoint=0, shared=0, disjoint=0) for key in keys}
    for i, key in enumerate(keys):
        item = result[key]
        parents = []
        # Inspect smallest supersets first. Skip ancestors of an existing parent.
        for j in reversed(range(i)):
            other = result[keys[j]]
            if edges[i] < edges[j]:
                if not any(edges[p] < edges[j] for p in parents):
                    parents.append(j)
                    item["parents"].append(keys[j])
                    other["children"].append(key)
                    item["level"] = max(item["level"], other["level"] + 1)
                continue
            if not edges[i].isdisjoint(edges[j]):
                relation = "overlap"
            elif nodes[i].isdisjoint(nodes[j]):
                relation = "disjoint"
            elif nodes[i] & nodes[j] <= ends[i] & ends[j]:
                relation = "endpoint"
            else:
                relation = "shared"
            item[relation] += 1
            other[relation] += 1
    return result


def select_forest(regions, branches, seconds=15):
    """Solve each sibling set exactly, then recurse into selected parents only."""
    from functools import lru_cache
    from time import monotonic

    deadline = monotonic() + seconds
    by_key = {e.key: e for e in branches}
    order = sorted(regions, key=lambda r: (-r.span, r.start, r.end))
    edges = [set(r.branches) for r in order]
    interior = [set(r.interior) for r in order]
    nodes = [s.union((r.start, r.end)) for s, r in zip(interior, order)]
    costs = []
    for i, r in enumerate(order):
        internal = sum(by_key[k].source in interior[i] or by_key[k].target in interior[i]
                       for k in r.external)
        costs.append((len(r.branches), -internal, internal - len(r.external)))

    def compatible(i, j):
        return (edges[i].isdisjoint(edges[j]) and interior[i].isdisjoint(nodes[j])
                and interior[j].isdisjoint(nodes[i]))

    @lru_cache(None)
    def solve(pool):
        if not pool:
            return ((), 0, 0, 0), ()
        # A nonempty optimal selection must include a maximum-span candidate.
        # Compare complete suffixes before breaking ties on coverage or contacts.
        best = None
        for k, i in enumerate(pool):
            if monotonic() >= deadline:
                raise TimeoutError("子网选择超时，未生成完整森林")
            if order[i].span != order[pool[0]].span:
                break
            rest = tuple(j for j in pool[k+1:] if compatible(i, j))
            (spans, count, inner, side), selected = solve(rest)
            n, a, b = costs[i]
            score = ((order[i].span,) + spans, count + n, inner + a, side + b)
            if best is None or score > best[0]:
                best = score, (i,) + selected
        return best

    keys = [f"{r.start}-{r.end}" for r in order]
    forest = {}
    pending = [(None, 1, tuple(range(len(order))))]
    for parent, level, pool in pending:
        for i in solve(pool)[1]:
            key = keys[i]
            forest[key] = dict(level=level, parent=parent, children=[],
                               inner=-costs[i][1], side=-costs[i][2])
            if parent is not None:
                forest[parent]["children"].append(key)
            children = tuple(j for j in pool if edges[j] < edges[i])
            if children:
                pending.append((key, level+1, children))
    return forest
