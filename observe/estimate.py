"""Recover transport-graph edges from the GossipSub copies a compromised node receives.

Observer o knows its direct peers. For every signature it records which peer sent each copy
and when. t1 is the median arrival time of the peers' own signatures, which took one hop. A copy
of s's signature that arrives from peer n one hop later (t1 + 0.5*delta to t1 + 1.5*delta) left
n one hop after s published, so n and s share an edge.

Observation levels:
  O0  the observer's own peer list
  O1  plus the first copy of each signature
  O2  plus every duplicate copy

delta is the added validator wait plus half its jitter, or 2 ms when none was added. With
--measure-delta each observer instead uses the time from its own publication to t1.
Ground truth is used only for scoring.

Usage (from the repository root): python3 -m observe.estimate [--measure-delta] RESULTS_DIR...
"""
import argparse
import csv
import itertools
import json
import statistics
from collections import defaultdict
from pathlib import Path

from run import NODE_IDS as NODES

OBSERVER_COUNTS = (1, 2, 4)
LEVELS = ("O0", "O1", "O2")
LOOPBACK_HOP_MS = 2.0


def edge(a, b):
    return tuple(sorted((a, b)))


def edges_of(adjacency):
    return {edge(a, b) for a in adjacency for b in adjacency[a]}


# Loading launches

def run_dirs(results_dir):
    return sorted(p for p in results_dir.iterdir() if p.is_dir())


def topology(config):
    return f"{config['layout']}-{config['degree']}"


def load_run(run):
    """Return the true adjacency, the per-node traces and the launch configuration."""
    adjacency = {n: set() for n in NODES}
    with (run / "neighbors.csv").open() as f:
        for row in csv.DictReader(f):
            for peer in row["peers"].split():
                adjacency[row["node"]].add(peer)
                adjacency[peer].add(row["node"])
    config = json.loads((run / "config.json").read_text())
    traces = json.loads((run / "trace.json").read_text())
    return adjacency, traces, config


def nominal_delta(config):
    return (config.get("hop_delay_ms", 0) + config.get("hop_jitter_ms", 0) / 2) or LOOPBACK_HOP_MS


def arrivals(trace, observer):
    """Per signer: {sending peer: time of its first copy in ms}, and the first copy overall."""
    copies, first = defaultdict(dict), {}
    for row in trace:
        if row["kind"] not in ("first", "dup") or row["src"] == observer:
            continue
        t = row["t"] / 1e6
        copies[row["src"]].setdefault(row["from"], t)
        if row["kind"] == "first":
            first[row["src"]] = (row["from"], t)
    return copies, first


# Estimators (no ground truth)

def estimate_edges(peers, observer, trace, delta=None):
    """Edges known to the observer at each level. delta=None measures one hop locally."""
    copies, first = arrivals(trace, observer)
    t1 = statistics.median(copies[p][p] for p in peers if p in copies[p])
    if delta is None:
        published = next(r["t"] / 1e6 for r in trace if r["kind"] == "publish")
        delta = max(t1 - published, 0.5)

    def one_hop_late(t):
        return 0.5 * delta <= t - t1 < 1.5 * delta

    known = {edge(observer, p) for p in peers}
    levels = {"O0": known, "O1": set(known), "O2": set(known)}
    for signer in set(NODES) - {observer}:
        if signer in first:
            sender, t = first[signer]
            if sender != signer and one_hop_late(t):
                levels["O1"].add(edge(sender, signer))
        for sender, t in copies[signer].items():
            if sender != signer and sender in peers and one_hop_late(t):
                levels["O2"].add(edge(sender, signer))
    return levels


def estimate_ring(peers, observer, trace):
    """A connected degree-2 graph is a ring: split signers by the peer that delivered them first,
    then order each side by arrival."""
    _, first = arrivals(trace, observer)
    sides = {p: [p] for p in peers}
    for signer, (sender, _) in sorted(first.items(), key=lambda item: item[1][1]):
        if signer not in peers and sender in sides:
            sides[sender].append(signer)
    left, right = sides.values()
    chain = left[::-1] + [observer] + right
    return {edge(a, b) for a, b in zip(chain, chain[1:])} | {edge(chain[0], chain[-1])}


def looks_like_ring(peers, estimated):
    """A degree-4 ring has three edges among each node's peers; rewiring removes most of them."""
    return sum(pair in estimated for pair in itertools.combinations(sorted(peers), 2)) >= 2


# Scoring against ground truth

def recall_precision(predicted, truth):
    hits = len(predicted & truth)
    return hits / len(truth), hits / len(predicted)


def ideal_recall(observers, adjacency, truth):
    """Share of edges touching an observer or one of its peers."""
    seen = set(observers).union(*(adjacency[o] for o in observers))
    return sum(a in seen or b in seen for a, b in truth) / len(truth)


def first_copy_diagnostics(adjacency, traces):
    """Share of first senders one hop closer to the source, duplicate/IDONTWANT counts, message size.

    The stored key shortest_first checks only the sending neighbor, not the full delivery path.
    """
    def distances(source):
        dist, queue = {source: 0}, [source]
        for u in queue:
            for v in adjacency[u]:
                if v not in dist:
                    dist[v] = dist[u] + 1
                    queue.append(v)
        return dist

    dist = {n: distances(n) for n in NODES}
    shortest = firsts = duplicates = idontwant = size = 0
    for observer, trace in traces.items():
        for row in trace:
            if row["kind"] == "first" and row["src"] != observer:
                firsts += 1
                shortest += dist[row["src"]][row["from"]] + 1 == dist[row["src"]][observer]
            duplicates += row["kind"] == "dup"
            idontwant += row.get("idontwant", 0) if row["kind"] == "control" else 0
            if row["kind"] == "publish":
                size = max(size, row.get("size", 0))
    return shortest / firsts, duplicates, idontwant, size


# Aggregation

def mean(values):
    return round(sum(values) / len(values), 3)


def analyze(results_dir, measure_delta):
    scores = defaultdict(list)          # (topology, k, level) -> [(recall, precision)]
    classified = defaultdict(list)      # (topology, k) -> [1 correct, 0 wrong, 0.5 tie]
    diagnostics = defaultdict(list)
    for run in run_dirs(results_dir):
        adjacency, traces, config = load_run(run)
        name = topology(config)
        truth = edges_of(adjacency)
        delta = None if measure_delta else nominal_delta(config)
        estimates = {o: estimate_edges(adjacency[o], o, traces[o], delta) for o in NODES}
        diagnostics[name].append(first_copy_diagnostics(adjacency, traces))

        for k in OBSERVER_COUNTS:
            for observers in itertools.combinations(NODES, k):
                for level in LEVELS:
                    predicted = set().union(*(estimates[o][level] for o in observers))
                    scores[(name, k, level)].append(recall_precision(predicted, truth))
                scores[(name, k, "ideal")].append((ideal_recall(observers, adjacency, truth), 1.0))
                if name != "ring-2":
                    votes = sum(looks_like_ring(adjacency[o], estimates[o]["O2"]) for o in observers)
                    margin = votes - k / 2
                    classified[(name, k)].append(0.5 if margin == 0 else float((margin > 0) == (name == "ring-4")))
        if name == "ring-2":
            for o in NODES:
                scores[(name, 1, "O1+ring")].append(recall_precision(estimate_ring(adjacency[o], o, traces[o]), truth))

    result = {"edges": {}, "classification": {}, "diagnostics": {}}
    for (name, k, level), values in sorted(scores.items()):
        result["edges"].setdefault(name, {}).setdefault(str(k), {})[level] = {
            "recall": mean([r for r, _ in values]), "precision": mean([p for _, p in values])}
    for k in OBSERVER_COUNTS:
        if ("ring-4", k) in classified and ("rewired-4", k) in classified:
            ring, rewired = (statistics.fmean(classified[(t, k)]) for t in ("ring-4", "rewired-4"))
            result["classification"][str(k)] = {
                "ring4": round(ring, 3), "rewired4": round(rewired, 3), "balanced": round((ring + rewired) / 2, 3)}
    for name, values in diagnostics.items():
        result["diagnostics"][name] = {
            "shortest_first": mean([v[0] for v in values]),
            "dup_copies": round(sum(v[1] for v in values) / len(values)),
            "idontwant": round(sum(v[2] for v in values) / len(values)),
            "message_bytes": max(v[3] for v in values),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, nargs="+", help="directories written by observe.collect")
    parser.add_argument("--measure-delta", action="store_true", help="each observer measures one hop itself")
    args = parser.parse_args()
    print(json.dumps({d.name: analyze(d, args.measure_delta) for d in args.results}, indent=1))


if __name__ == "__main__":
    main()
