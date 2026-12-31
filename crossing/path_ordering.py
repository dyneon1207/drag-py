"""Ordering on fixed layers. No node coordinates or circular arcs are fitted."""

import random
from time import monotonic
from collections import defaultdict
from itertools import pairwise
from functools import lru_cache
from typing import NamedTuple

from graph import GraphAttr, Hierarchy

from .BarycentricHeuristic import BarycentricHeuristic
from .FastCrossingCounter import count_double_layer_crossings
from .convexity import EPS, convex_conflict, ellipse_factors, propagate


class OrderingScore(NamedTuple):
    """Tuple comparison defines the priority of all complete layouts."""

    infeasible: int
    crossings: int
    convex: float
    change: float

    def report(self):
        return self.crossings, self.convex, self.infeasible, self.change


def _prefix_conflicts(intervals):
    """Largest forced move against each direction in every prefix."""
    high, low = -float("inf"), float("inf")
    right = left = 0.0
    for lower, upper in intervals:
        right = max(right, high - upper)
        left = max(left, lower - low)
        yield right, left
        high, low = max(high, lower), min(low, upper)


def interval_conflict(intervals):
    """Minimum worst violation with at most one horizontal reversal (§4.4)."""
    suffix = list(_prefix_conflicts(reversed(intervals)))
    # Reversing the suffix also reverses the direction of travel.
    return min(
        min(max(r, back_r), max(l, back_l))
        for (r, l), (back_r, back_l) in zip(
            _prefix_conflicts(intervals), reversed(suffix)
        )
    )


def _relative(slot, size):
    return slot / (size - 1) if size > 1 else 0.5


def _paths(starts, interior, successors):
    for u in starts:
        if u in interior:
            continue
        for v in successors[u]:
            if v not in interior:
                continue
            path = [u, v]
            while path[-1] in interior:
                path.append(successors[path[-1]][0])
            yield tuple(path)


class PathOrdering:
    deadline = None

    def expired(self):
        return self.deadline is not None and monotonic() >= self.deadline

    def __init__(self, h, demands=None, canvas_width=None):
        self.h = h
        self.layers = h.layers
        g = h.graph()
        self.rank = {u: k for k, row in enumerate(h.layers) for u in row}
        self.out = {u: tuple(g.out_neighbours(u)) for u in self.rank}
        self.inc = {u: tuple(g.in_neighbours(u)) for u in self.rank}
        self.edges = [[] for _ in h.layers]
        for u, vs in self.out.items():
            for v in vs:
                if self.rank[v] == self.rank[u] + 1:
                    self.edges[self.rank[u]].append((u, v))
        serial = {u for u in self.rank if len(self.out[u]) == len(self.inc[u]) == 1}
        self.dummy = {u for u in serial if g.is_dummy_node(u)}
        self.long = list(_paths(self.rank, self.dummy, self.out))
        self.long_set = set(self.long)
        self.chain_cost = lru_cache(maxsize=8192)(convex_conflict)
        # A feedback edge does not continue the forward flow on either side.
        self.feedback = {p for p in self.long if (p[0], p[-1]) in h.reversed_branches}
        for u, v in h.reversed_branches:
            serial.discard(u)
            serial.discard(v)
        self.serial = [
            p
            for p in _paths(self.rank, serial, self.out)
            if any(u not in self.dummy for u in p[1:-1])
        ]
        self.paths = self.long + self.serial
        self.by_node = defaultdict(set)
        for p in self.paths:
            for u in p:
                self.by_node[u].add(p)

        # With the positioning module's uniform gap, row demand is order invariant.
        if demands is not None:
            self.width = {u: w for d in demands for u, w in zip(d["objects"], d["q"])}
            self.gap = [d["g_min"] for d in demands]
        else:
            self.width = {
                u: GraphAttr.node_size * (1 if u in self.dummy else 2)
                for u in self.rank
            }
            self.gap = [GraphAttr.node_dist] * len(h.layers)
        spans = [
            sum(self.width[u] for u in row) + len(row) * self.gap[k]
            for k, row in enumerate(h.layers)
        ]
        factors = ellipse_factors(len(spans))
        self.capacity = max((r / f for r, f in zip(spans, factors)), default=0.0)
        self.scale = canvas_width or self.capacity or 1.0
        self.space = [self.scale * f for f in factors]
        self.overflow = [k + 1 for k, r in enumerate(spans) if r > self.space[k] + EPS]
        self.refresh()

    def refresh(self):
        self.pos = {u: j for row in self.layers for j, u in enumerate(row)}
        self.relative = {
            u: _relative(self.pos[u], len(self.layers[k])) for u, k in self.rank.items()
        }

    def crossings(self):
        return sum(
            count_double_layer_crossings(a, b, edges)
            for a, b, edges in zip(self.layers, self.layers[1:], self.edges)
        )

    def continuity(self, paths):
        turns = 0
        change = 0.0
        for path in paths:
            prev = self.relative[path[0]]
            last = direction = flips = 0
            total = 0.0
            for i, u in enumerate(path[1:]):
                x = self.relative[u]
                step = x - prev
                if i:
                    total += abs(step - last)
                if step:
                    flips += direction * step < 0
                    direction = step
                prev, last = x, step
            if path not in self.feedback:
                turns += max(0, flips - 1)
            change += total / (len(path) - 2)
        return turns, round(change, 10)

    def zigzag_branches(self):
        """Map flagged paths back to real edges, including serial paths."""
        branches = set()
        for path in self.paths:
            turns, _ = self.continuity([path])
            if turns:
                branches.update(pairwise(u for u in path if u not in self.dummy))
        return sorted(branches)

    def _row_bounds(self, k):
        row, gap, space = self.layers[k], self.gap[k], self.space[k]
        cursor = -space / 2 + gap / 2
        slack = space - sum(self.width[u] + gap for u in row)
        for u in row:
            x = cursor + self.width[u] / 2
            yield u, (x, x + slack)
            cursor += self.width[u] + gap

    def _bounds(self):
        return dict(item for k in range(len(self.layers)) for item in self._row_bounds(k))

    def _score(self, bounds, affected, cross, conflicts=()):
        costs = [((p[0], p[-1]), self.chain_cost(tuple(bounds[u] for u in p)))
                 for p in affected if p in self.long_set]
        bad = set(conflicts)
        bad.update(chain for chain, cost in costs if cost > EPS)
        return OrderingScore(len(bad), cross,
                             round(sum(c for _, c in costs) / self.scale, 10), self.continuity(affected)[1])

    def _complete_score(self, bounds, cross):
        self.propagation = propagate(self.layers, self.long, bounds)
        conflicts = self.propagation["chains"] if self.propagation["status"] == "conflict" else ()
        return self._score(bounds, self.paths, cross, conflicts)

    def conflict_paths(self):
        if getattr(self, "propagation", {}).get("status") != "conflict":
            return []
        chains = set(self.propagation["chains"])
        return [p for p in self.long if (p[0], p[-1]) in chains]

    def score(self):
        return self._complete_score(self._bounds(), self.crossings())

    def greedy(self, *, interior=False):
        """Compare the complete lexicographic objective on the affected paths."""
        bounds = self._bounds()
        changed = True
        while changed:
            changed = False
            for k, row in enumerate(self.layers):
                if self.expired():
                    self.h.update_all_nodes_pos()
                    return
                # Keep the contour and both terminal interfaces fixed.
                if interior and not 1 < k < len(self.layers) - 2:
                    continue
                slots = range(1, len(row) - 2) if interior else range(len(row) - 1)
                for i in slots:
                    u, v = row[i : i + 2]
                    delta = 0
                    for adj in (self.inc, self.out):
                        for a in adj[u]:
                            for b in adj[v]:
                                delta += (self.pos[a] < self.pos[b]) - (
                                    self.pos[a] > self.pos[b]
                                )
                    affected = self.by_node[u] | self.by_node[v]
                    if not affected and delta >= 0:
                        continue
                    before = self._score(bounds, affected, 0)
                    old_u, old_v = bounds[u], bounds[v]
                    row[i], row[i + 1] = v, u
                    bounds.update(self._row_bounds(k))
                    r = self.relative
                    r[u], r[v] = r[v], r[u]
                    if self._score(bounds, affected, delta) >= before:
                        row[i], row[i + 1] = u, v
                        bounds[u], bounds[v] = old_u, old_v
                        r[u], r[v] = r[v], r[u]
                        continue
                    self.pos[u], self.pos[v] = i + 1, i
                    changed = True
        self.h.update_all_nodes_pos()

    def _slots(self, path, i, *, wide=False, endpoints=False):
        u = path[i]
        n = len(self.layers[self.rank[u]])
        old = self.pos[u]
        if i == 0 or i == len(path) - 1:
            if endpoints:
                return range(max(0, old - 1), min(n, old + 2))
            return [old]
        if wide or n <= 7:
            return range(n)
        t = i / (len(path) - 1)
        target = (1 - t) * self.relative[path[0]] + t * self.relative[path[-1]]
        return sorted(
            {
                0,
                n - 1,
                old,
                max(0, old - 1),
                min(n - 1, old + 1),
                round(target * (n - 1)),
            }
        )

    def _transition(self, u, v, left, right):
        """Crossings of u-v against background edges for each slot pair."""
        # Sweep the upper slot across background sources. Each passed edge
        # adds one crossing below its target and removes one above it.
        k = self.rank[u]
        events = [[] for _ in self.layers[k]]
        counts = [0] * len(self.layers[k + 1])
        for a, b in self.edges[k]:
            if a == u or b == v:
                continue
            x = self.pos[a] - (self.pos[a] > self.pos[u])
            y = self.pos[b] - (self.pos[b] > self.pos[v])
            events[x].append(y)
            counts[y] += 1
        costs = {}
        passed = start = 0
        for j in left:
            while passed < j:
                for y in events[passed]:
                    start += 1
                    counts[y] -= 2
                passed += 1
            row = [start]
            for delta in counts[:-1]:
                row.append(row[-1] + delta)
            costs[j] = {r: row[r] for r in right}
        return costs

    def _endpoint_delta(self, u, chain_neighbour, slot):
        """Other incident edges of a real endpoint shifted by one slot."""
        if slot == self.pos[u]:
            return 0
        v = self.layers[self.rank[u]][slot]
        direction = 1 if slot > self.pos[u] else -1
        delta = 0
        for adj in (self.inc, self.out):
            for a in adj[u]:
                if a == chain_neighbour:
                    continue
                for b in adj[v]:
                    delta += (self.pos[a] < self.pos[b]) - (self.pos[a] > self.pos[b])
        return direction * delta

    def proposals(self, path, *, wide=False, endpoints=False, limit=4):
        """Generate local DP candidates. Only the full hull score accepts a move."""
        slots = [
            self._slots(path, i, wide=wide, endpoints=endpoints)
            for i in range(len(path))
        ]
        values = [
            {j: _relative(j, len(self.layers[self.rank[u]])) for j in row}
            for u, row in zip(path, slots)
        ]
        # Direction must survive equal-position steps. The first reversal
        # is free, so a suffix depends on whether that allowance was used.
        # Wide search also tries minimum-crossing paths missed by the ordinal proxy.
        count_turns = not wide and path not in self.feedback
        modes = ((0, False), (-1, False), (1, False), (-1, True), (1, True)) if count_turns else ((0, False),)
        end = {k: (0, self._endpoint_delta(path[-1], path[-2], k)) for k in slots[-1]}
        suffix = dict.fromkeys(modes, end)
        arcs = [{} for _ in path]
        for i in range(len(path) - 2, -1, -1):
            if self.expired():
                return []
            costs = self._transition(path[i], path[i + 1], slots[i], slots[i + 1])
            best = {mode: {} for mode in modes}
            for j, row in costs.items():
                x = values[i][j]
                transitions = [
                    (k, c, (values[i + 1][k] > x) - (values[i + 1][k] < x))
                    for k, c in row.items()
                ]
                for mode in modes:
                    direction, turned = mode
                    minimum = None
                    choices = []
                    for k, c, sign in transitions:
                        reverse = sign * direction < 0
                        following = (sign or direction, turned or reverse) if count_turns else mode
                        turns, cross = suffix[following][k]
                        cost = (turns + (count_turns and turned and reverse), cross + c)
                        if minimum is None or cost < minimum:
                            minimum = cost
                            choices = [(k, following)]
                        elif cost == minimum:
                            choices.append((k, following))
                    best[mode][j] = minimum
                    arcs[i][j, mode] = choices
            suffix = best
        start_mode = (0, False)
        starts = {
            j: (turns, c + self._endpoint_delta(path[0], path[1], j))
            for j, (turns, c) in suffix[start_mode].items()
        }
        minimum = min(starts.values())
        states = {
            (None, j, start_mode): [(0.0, (j,))]
            for j, c in starts.items()
            if c == minimum
        }
        for i in range(1, len(path)):
            if self.expired():
                return []
            updated = defaultdict(list)
            for (t, j, mode), prefixes in states.items():
                for k, following in arcs[i - 1][j, mode]:
                    bend = (
                        abs(values[i][k] - 2 * values[i - 1][j] + values[i - 2][t])
                        if i > 1
                        else 0.0
                    )
                    for change, prefix in prefixes:
                        updated[j, k, following].append((change + bend, prefix + (k,)))
            states = {key: sorted(items)[:limit] for key, items in updated.items()}
        finalists = sorted(item for group in states.values() for item in group)
        return [item[1] for item in finalists[:limit]]

    def coordinate(self, paths, *, wide=False, endpoints=False, feedback=False):
        accepted = 0
        bounds = self._bounds()

        def local_score(pairs, affected):
            if feedback:
                return self._complete_score(bounds, self.crossings())
            cross = sum(
                count_double_layer_crossings(
                    self.layers[k], self.layers[k + 1], self.edges[k]
                )
                for k in pairs
            )
            return self._score(bounds, affected, cross)

        def apply(moves, undo=False):
            for k, old, new in moves:
                if undo:
                    old, new = new, old
                row = self.layers[k]
                row.insert(new, row.pop(old))
                for j, u in enumerate(row):
                    self.pos[u] = j
                    self.relative[u] = _relative(j, len(row))
                bounds.update(self._row_bounds(k))

        for path in paths:
            if self.expired():
                break
            if any(self.rank[v] != self.rank[u] + 1 for u, v in pairwise(path)):
                continue
            trials = []
            for slots in self.proposals(path, wide=wide, endpoints=endpoints):
                moves = [
                    (self.rank[u], self.pos[u], slot)
                    for u, slot in zip(path, slots)
                    if self.pos[u] != slot
                ]
                if moves:
                    trials.append(moves)
            if not trials:
                continue
            # Use the same background for every candidate, including edges
            # outside the chain's span when a real endpoint changes position.
            rows = {k for moves in trials for k, _, _ in moves}
            pairs = {
                i for k in rows for i in (k - 1, k) if 0 <= i < len(self.layers) - 1
            }
            affected = {
                p for k in rows for u in self.layers[k] for p in self.by_node[u]
            }
            best = local_score(pairs, affected)
            winner = None
            for moves in trials:
                apply(moves)
                score = local_score(pairs, affected)
                apply(moves, undo=True)
                if score < best:
                    best, winner = score, moves
            if winner:
                apply(winner)
                accepted += 1
        self.h.update_all_nodes_pos()
        return self._complete_score(bounds, self.crossings()), accepted


class PathAwareOrdering(BarycentricHeuristic):
    """Alternate directional and bidirectional sweeps on a fixed hierarchy."""

    def run(self, h: Hierarchy, demands=None, canvas_width=None, *, contour=None, align_terminals=None, seconds=120.0) -> None:
        started = monotonic()
        search = PathOrdering(h, demands, canvas_width)
        search.deadline = started + seconds
        self.initial_score = self.best_score = search.score()
        best = [row[:] for row in h.layers]
        self.iterations = self.chain_moves = self.serial_moves = 0
        self.feedback_rounds = self.feedback_moves = 0
        self.feedback_chains = []
        for restart in range(self.random_iters):
            if restart:
                for row in h.layers:
                    random.shuffle(row)
                h.update_all_nodes_pos()
            failures = 0
            seen = set()
            while failures < self.forgiveness and not search.expired():
                phase = self.iterations % 4
                signature = (phase, bool(failures), tuple(map(tuple, h.layers)))
                if signature in seen:
                    break
                seen.add(signature)
                self.barycenter(h, phase, bidirectional=phase >= 2)
                search.refresh()
                if self.trans:
                    search.greedy()
                score, moves = search.coordinate(search.long)
                self.chain_moves += moves
                self.iterations += 1
                if score < self.best_score:
                    self.best_score = score
                    best = [row[:] for row in h.layers]
                    failures = 0
                else:
                    failures += 1
        self.vnd_passes = self.wide_moves = self.endpoint_moves = 0

        def restore():
            for row, saved in zip(h.layers, best):
                row[:] = saved
            h.update_all_nodes_pos()
            search.refresh()

        restore()
        # Each accepted neighborhood resets the search. A rejected greedy
        # sweep may change the intervals, so retry the chain alone from the incumbent.
        while not search.expired():
            self.vnd_passes += 1
            if self.trans:
                search.greedy()
            score, moves = search.coordinate(search.long)
            self.chain_moves += moves
            if search.expired() and score >= self.best_score:
                restore()
                break
            if score >= self.best_score and h.layers != best:
                restore()
                score, moves = search.coordinate(search.long)
                self.chain_moves += moves
            if score >= self.best_score:
                score, moves = search.coordinate(search.long, wide=True)
                self.wide_moves += moves
            if score >= self.best_score and search.serial:
                score, moves = search.coordinate(search.serial, wide=True)
                self.serial_moves += moves
            if score >= self.best_score:
                score, moves = search.coordinate(
                    search.paths, wide=True, endpoints=True
                )
                self.endpoint_moves += moves
            if score >= self.best_score:
                restore()
                score = search.score()
                feedback_paths = search.conflict_paths()
                if not feedback_paths:
                    break
                self.feedback_chains = [(p[0], p[-1]) for p in feedback_paths]
                score, moves = search.coordinate(
                    feedback_paths, wide=True, endpoints=True, feedback=True
                )
                self.feedback_rounds += 1
                self.feedback_moves += moves
            if score >= self.best_score:
                restore()
                break
            self.best_score = score
            best = [row[:] for row in h.layers]
        # Contour construction is a separate placement step with its own solver limit.
        elapsed = monotonic() - started
        h.ellipse_contour = bool(contour and contour(h, search.long))
        if h.ellipse_contour:
            search.refresh()
            if h.contour_terminals and self.trans:
                search.greedy(interior=True)
        alignment = align_terminals(h) if align_terminals else None
        if h.ellipse_contour or (alignment and alignment["changed_layers"]):
            search.refresh()
            self.best_score = search.score()
        self.geometry = {
            "terminal_alignment": alignment,
            "order_seconds": seconds, "order_elapsed": elapsed,
            "order_stop": "time_limit" if elapsed >= seconds else "completed",
        }
        self.record_order(h, search)

    def record_order(self, h, search):
        self.min_cross = self.best_score.crossings
        self.zigzag_branches = search.zigzag_branches()
        bounds = search._bounds()
        self.geometry.update({
            "ellipse_contour": h.ellipse_contour,
            "capacity_width": search.capacity, "reference_width": search.scale,
            "overflow_layers": search.overflow,
            "propagation": propagate(h.layers, search.long, bounds),
            "extra_turns": search.continuity(search.paths)[0],
            "interval_conflict": sum(interval_conflict([bounds[u] for u in p])
                                     for p in search.long) / search.scale,
        })

    def barycenter(self, h: Hierarchy, i: int, bidirectional=False) -> None:
        g = h.graph()
        weights = {}

        def relative(v):
            return _relative(h.get_pos(v), len(h.get_layer(v)))

        downward = i % 2 == 0
        order = range(1, h.size()) if downward else range(h.size() - 2, -1, -1)
        for k in order:
            row = h.layers[k]
            for u in row:
                neighbours = g.in_neighbours(u) if downward else g.out_neighbours(u)
                if not neighbours:
                    weights[u] = relative(u)
                    continue
                weight = sum(relative(v) for v in neighbours) / len(neighbours)
                if bidirectional and g.is_dummy_node(u):
                    other = g.out_neighbours(u) if downward else g.in_neighbours(u)
                    if other:
                        weight = 0.75 * weight + 0.25 * relative(other[0])
                weights[u] = weight
            row.sort(key=lambda u: weights[u])
            for j, u in enumerate(row):
                h.set_pos(u, j)
