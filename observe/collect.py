"""Collect per-copy GossipSub arrival traces on the three topologies.

Each launch writes config.json, peer_ids.json, neighbors.csv, quorum.csv and trace.json.
Usage (from the repository root): python3 -m observe.collect OUTPUT_DIR [options]
"""
import argparse
import csv
import json
import random
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from run import NODE_IDS, WARMUP_SECONDS, NodeNetwork, ring_edges, write_quorums

PROJECT = Path(__file__).resolve().parents[1]
DRAIN_SECONDS = 1.0  # keep nodes alive after quorum so late duplicate copies are traced


# Layouts: seeded label placement and degree-preserving rewiring

def shuffle(seed, purpose, items):
    shuffled = list(items)
    random.Random(f"{seed}/{purpose}").shuffle(shuffled)
    return shuffled


def adjacency(edges):
    graph = {name: set() for name in NODE_IDS}
    for a, b in edges:
        graph[a].add(b)
        graph[b].add(a)
    return graph


def is_connected(edges):
    graph = adjacency(edges)
    reached = set()
    pending = [NODE_IDS[0]]
    while pending:
        p = pending.pop()
        if p not in reached:
            reached.add(p)
            pending.extend(graph[p] - reached)
    return len(reached) == len(graph)


def make_edges(seed, layout, degree):
    edges = ring_edges(shuffle(seed, "position", NODE_IDS), degree)
    if layout == "rewired":
        rng = random.Random(f"{seed}/rewire")
        # Symmetric double-edge swaps; preserve simple, connected, regular graphs.
        for _ in range(10 * len(edges)):
            while True:
                first, second = rng.sample(sorted(edges), 2)
                a, b = first
                c, d = second
                if len({a, b, c, d}) != 4:
                    continue
                if rng.randrange(2):
                    c, d = d, c
                new = {tuple(sorted((a, c))), tuple(sorted((b, d)))}
                if new & edges:
                    continue
                candidate = (edges - {first, second}) | new
                if is_connected(candidate):
                    edges = candidate
                    break
    if not is_connected(edges) or any(len(v) != degree for v in adjacency(edges).values()):
        raise ValueError("invalid generated graph")
    return edges


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


def event_line(event, align_ms):
    """Plain event, or "EVENT UNIX_NANOS" so that every node publishes at the same instant."""
    if align_ms <= 0:
        return event
    return f"{event} {time.time_ns() + int(align_ms * 1e6)}"


def check_peers(network, expected):
    """Confirm that every node's direct peers match the generated graph; return peer-ID labels."""
    snapshots = network.peer_snapshots()
    peer_ids = {n: address.rsplit("/", 1)[1] for n, address in network.addresses.items()}
    label = {pid: n for n, pid in peer_ids.items()}
    for n in NODE_IDS:
        if {label[p] for p in snapshots[n]["direct"]} != expected[n]:
            raise RuntimeError(f"unexpected direct peers at {n}")
    return peer_ids, label


def relabel(trace, label):
    """Replace peer IDs in a node's trace with node letters."""
    return [{**row, "from": label.get(row.get("from"), row.get("from")),
             "src": label.get(row.get("src"), row.get("src"))} for row in trace]


def collect(binary, dest, seed, layout, degree, opts):
    """Run one launch and write its files to dest. Return the number of nodes that reached quorum."""
    dest.mkdir()
    edges = make_edges(seed, layout, degree)
    start_order = shuffle(seed, "start", NODE_IDS)
    dispatch_order = shuffle(seed, "dispatch", NODE_IDS)
    event = "event-" + uuid.uuid4().hex
    write_json(dest / "config.json", dict(
        seed=seed, layout=layout, degree=degree, edges=sorted(edges), start_order=start_order,
        dispatch_order=dispatch_order, event=event, hop_delay_ms=opts.hop_delay_ms,
        hop_jitter_ms=opts.hop_jitter_ms, pad=opts.pad, align_ms=opts.align_ms))
    expected = adjacency(edges)

    with tempfile.TemporaryDirectory(prefix="quorum-obs-") as work:
        work = Path(work)
        trace_dir = work / "traces"
        trace_dir.mkdir()
        subprocess.run([binary, "-setup"], cwd=work, check=True)
        network = NodeNetwork(["-trace-dir", str(trace_dir), "-hop-delay", f"{opts.hop_delay_ms}ms",
                               "-hop-jitter", f"{opts.hop_jitter_ms}ms", "-pad", str(opts.pad)])
        try:
            network.start(binary, work, degree, edges=edges, start_order=start_order, observe=True)
            time.sleep(WARMUP_SECONDS)
            peer_ids, label = check_peers(network, expected)
            write_json(dest / "peer_ids.json", peer_ids)
            with (dest / "neighbors.csv").open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["node", "peers"])
                writer.writerows((n, " ".join(sorted(expected[n]))) for n in NODE_IDS)

            started = time.monotonic()
            network.send_event(event_line(event, opts.align_ms), dispatch_order)
            latencies = network.collect_quorum_latencies(event, started)
            time.sleep(DRAIN_SECONDS)
            write_quorums(dest / "quorum.csv", latencies, network.quorum_signers)
        finally:
            network.stop()  # nodes write their traces on exit
        traces = {n: relabel(json.loads((trace_dir / f"{n}.json").read_text()), label) for n in NODE_IDS}
        write_json(dest / "trace.json", traces)
    return len(latencies)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, help="new directory for the launches")
    parser.add_argument("--blocks", type=int, default=24, help="number of seeds (default: %(default)s)")
    parser.add_argument("--first-seed", type=int, default=561000)
    parser.add_argument("--conditions", default="ring-2,ring-4,rewired-4", help="comma-separated LAYOUT-DEGREE")
    parser.add_argument("--hop-delay-ms", type=float, default=0, help="added validator wait before forwarding (ms)")
    parser.add_argument("--hop-jitter-ms", type=float, default=0, help="extra uniform random wait per hop")
    parser.add_argument("--pad", type=int, default=0, help="random payload bytes per signature message")
    parser.add_argument("--align-ms", type=float, default=0,
                        help="publish at a common instant this long after dispatch (0: publish on receipt)")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    conditions = [(layout, int(degree)) for layout, degree in (c.split("-") for c in args.conditions.split(","))]

    with tempfile.TemporaryDirectory(prefix="quorum-obs-bin-") as d:
        binary = Path(d) / "node"
        subprocess.run(["go", "build", "-o", binary, "."], cwd=PROJECT, check=True)
        for seed in range(args.first_seed, args.first_seed + args.blocks):
            for layout, degree in shuffle(seed, "conditions", conditions):
                name = f"{seed}-{layout}-{degree}"
                passed = collect(binary, args.output / name, seed, layout, degree, args)
                print(f"{name} {passed}/19", flush=True)


if __name__ == "__main__":
    main()
