"""Can a node cut planned on the estimated graph deny quorum on the true graph?

Dropped nodes relay nothing and withhold their own signature, so they leave the graph. An honest
node then collects only the signatures in its own connected component and reaches quorum only if
that component has at least 13 nodes.

The experiment selects the fewest nodes that leave every estimated component below 13
(at most 6 nodes). It uses the first solution in node-ID order, without balancing component
sizes. Success means the same removal also leaves every true component below 13.
A degree-2 observer uses the knowledge that its graph is a ring (estimate_ring).

In each launch, --samples sets of --recon reconnaissance nodes estimate the graph with the
estimate.py rule (O2, delta = configured hop delay).

Usage (from the repository root): python3 -m observe.attack halt [--recon K] RESULTS_DIR...
"""
import argparse
import itertools
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from observe.estimate import NODES, edges_of, estimate_edges, estimate_ring, load_run, nominal_delta, run_dirs, topology
from run import QUORUM_SIZE

WITHHOLDING = len(NODES) - QUORUM_SIZE + 1  # 7 silent signers deny quorum without any cut
INDEX = {n: i for i, n in enumerate(NODES)}
ALL = (1 << len(NODES)) - 1


# Graphs as bitmasks: bit i stands for NODES[i]

def to_mask(nodes):
    return sum(1 << INDEX[n] for n in nodes)


def neighbour_masks(adjacency):
    return [to_mask(adjacency[n]) for n in NODES]


def adjacency_of(edges):
    adjacency = {n: set() for n in NODES}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    return adjacency


def component_sizes(masks, dropped):
    """Sizes of the connected components left after removing the nodes in bitmask `dropped`."""
    remaining, sizes = ALL & ~dropped, []
    while remaining:
        component = frontier = remaining & -remaining
        while frontier:
            reach = 0
            while frontier:
                bit = frontier & -frontier
                reach |= masks[bit.bit_length() - 1]
                frontier ^= bit
            frontier = reach & remaining & ~component
            component |= frontier
        remaining &= ~component
        sizes.append(component.bit_count())
    return sizes


def halts(masks, dropped):
    return max(component_sizes(masks, dropped)) < QUORUM_SIZE


def min_halt_cut(masks):
    """Return the first minimum cut, or None if already halted or no cut below 7 exists."""
    if halts(masks, 0):
        return None
    for size in range(1, WITHHOLDING):
        for combo in itertools.combinations(range(len(NODES)), size):
            dropped = sum(1 << i for i in combo)
            if halts(masks, dropped):
                return dropped
    return None


def halt(true_masks, estimate):
    """Return (cut size, success), or None when the estimate yields no cut below WITHHOLDING."""
    cut = min_halt_cut(neighbour_masks(estimate))
    if cut is None:
        return None
    return cut.bit_count(), halts(true_masks, cut)


# Aggregation

def analyze(results_dir, recon_k, samples, rng):
    rows = defaultdict(lambda: defaultdict(list))
    for run in run_dirs(results_dir):
        adjacency, traces, config = load_run(run)
        row = rows[topology(config)]
        if config["degree"] == 2:
            estimates = {o: estimate_ring(adjacency[o], o, traces[o]) for o in NODES}
        else:
            delta = nominal_delta(config)
            estimates = {o: estimate_edges(adjacency[o], o, traces[o], delta)["O2"] for o in NODES}
        true_masks, true_edges = neighbour_masks(adjacency), edges_of(adjacency)
        row["true_cut"].append(min_halt_cut(true_masks).bit_count())

        combos = list(itertools.combinations(NODES, recon_k))
        if samples and len(combos) > samples:
            combos = rng.sample(combos, samples)
        for recon in combos:
            estimate = adjacency_of(set().union(*(estimates[o] for o in recon)))
            outcome = halt(true_masks, estimate)
            row["no_candidate"].append(outcome is None)
            row["success"].append(float(bool(outcome and outcome[1])))
            if outcome:
                row["cut"].append(outcome[0])
            row["recall"].append(len(edges_of(estimate) & true_edges) / len(true_edges))
    return rows


def summarize(rows):
    out = {}
    for name, row in rows.items():
        evaluations = len(row["success"])
        successes = int(sum(row["success"]))
        no_candidate = sum(row["no_candidate"])
        out[name] = {
            "runs": len(row["true_cut"]),
            "evaluations": evaluations,
            "success_count": successes,
            "no_candidate_count": no_candidate,
            "failed_cut_count": evaluations - successes - no_candidate,
            "min_cut_true": round(fmean(row["true_cut"]), 2),
            "success": round(fmean(row["success"]), 3),
            "cut_size": round(fmean(row["cut"]), 2) if row["cut"] else None,
            "edge_recall": round(fmean(row["recall"]), 3),
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["halt"])
    parser.add_argument("results", type=Path, nargs="+", help="directories written by observe.collect")
    parser.add_argument("--recon", type=int, default=1, help="reconnaissance nodes (default: %(default)s)")
    parser.add_argument("--samples", type=int, default=80, help="reconnaissance sets sampled per launch (default: %(default)s)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    print(json.dumps({d.name: summarize(analyze(d, args.recon, args.samples, rng))
                      for d in args.results}, indent=1))


if __name__ == "__main__":
    main()
