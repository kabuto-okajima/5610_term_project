"""Pick the worked examples quoted in the paper and write figures/examples.json.

  timing   Section IV-A: arrival times at observer B through neighbor E (seed 561000, four-neighbor ring)
  attack   Figure 3: the first four-observer outage, over runs and groups in order, that has exactly
           as many peers as the recorded wiring needs and fails because the map misses one link

Both use the 30 ms runs in observe/results/E-aligned-delay30 (raw traces, kept out of Git).
Usage (from the repository root): python3 -m figures.examples
"""
import itertools
import json
import statistics
from pathlib import Path

from observe.attack import adjacency_of, halts, min_halt_cut, neighbour_masks
from observe.estimate import NODES, arrivals, edges_of, estimate_edges, load_run, nominal_delta

RUNS = Path("observe/results/E-aligned-delay30")
OUT = Path(__file__).resolve().parent / "examples.json"


def groups(adjacency, removed):
    left, out = [n for n in NODES if n not in removed], []
    for n in left:
        if any(n in g for g in out):
            continue
        g, stack = {n}, [n]
        while stack:
            for v in adjacency[stack.pop()]:
                if v not in removed and v not in g:
                    g.add(v)
                    stack.append(v)
        out.append(sorted(g))
    return sorted(out, key=len, reverse=True)


def ring_order(adjacency):
    """Ring order of a four-neighbor ring: consecutive peers share two neighbors."""
    order = ["A"]
    while len(order) < len(NODES):
        cur = order[-1]
        order.append(next(v for v in sorted(adjacency[cur])
                          if len(adjacency[cur] & adjacency[v]) == 2 and v not in order))
    return order


def timing_example():
    adj, traces, cfg = load_run(RUNS / "561000-ring-4")
    o, via = "B", "E"
    copies, _ = arrivals(traces[o], o)
    t1 = statistics.median(copies[p][p] for p in adj[o] if p in copies[p])
    rel = lambda signer: round(copies[signer][via] - t1, 1)
    return {"observer": o, "via": via, "neighbors": sorted(adj[o]), "via_neighbors": sorted(adj[via]),
            "own_ms": {p: round(copies[p][p] - t1, 1) for p in sorted(adj[o])},
            "one_hop_ms": {s: rel(s) for s in ("I", "O")}, "two_hop_ms": {"L": rel("L")}}


def attack_example():
    for run in sorted(RUNS.glob("*-ring-4")):
        adj, traces, cfg = load_run(run)
        truth, true_masks = edges_of(adj), neighbour_masks(adj)
        need = min_halt_cut(true_masks).bit_count()
        single = {o: estimate_edges(adj[o], o, traces[o], nominal_delta(cfg))["O2"] for o in NODES}
        for obs in itertools.combinations(NODES, 4):
            est = adjacency_of(set().union(*(single[o] for o in obs)))
            cut = min_halt_cut(neighbour_masks(est))
            if cut is None or halts(true_masks, cut) or cut.bit_count() != need:
                continue
            missed = truth - edges_of(est)
            if len(missed) != 1:
                continue
            removed = [n for i, n in enumerate(NODES) if cut >> i & 1]
            return {"run": run.name, "observers": list(obs), "found": len(truth) - 1, "total": len(truth),
                    "needed": need, "removed": removed, "order": ring_order(adj),
                    "true_edges": sorted(map(list, truth)), "missed": sorted(map(list, missed)),
                    "map_groups": groups(est, set(removed)), "true_groups": groups(adj, set(removed))}


if __name__ == "__main__":
    OUT.write_text(json.dumps({"timing": timing_example(), "attack": attack_example()}, indent=1) + "\n")
    print(OUT)
