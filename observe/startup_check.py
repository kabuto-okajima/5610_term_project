"""Startup check of the halt criterion (paper, Section VIII "Scope").

For seeds 561000-561007, six randomly drawn peers are absent from startup (plus two full-membership
controls) in the four-neighbor ring and rewired layouts, with 0 and 30 ms waits. Each row records how
many peers the connected groups predict can reach quorum and how many did.
Result: observe/results/startup-check.csv (34 runs).
Usage (from the repository root): python3 -m observe.startup_check NEW_OUTPUT.csv
"""
import argparse
import csv
import json
import queue
import random
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from observe.collect import adjacency, make_edges, shuffle
from run import NODE_IDS, NodeNetwork, WARMUP_SECONDS

ROOT = Path(__file__).resolve().parents[1]


def eligible_count(neighbors):
    unvisited = set(neighbors)
    eligible = 0
    while unvisited:
        stack = [unvisited.pop()]
        count = 0
        while stack:
            current = stack.pop()
            count += 1
            newly_seen = neighbors[current] & unvisited
            unvisited.difference_update(newly_seen)
            stack.extend(newly_seen)
        if count >= 13:
            eligible += count
    return eligible


def read_until(net, deadline):
    try:
        return net._receive_until(deadline)
    except queue.Empty:
        raise TimeoutError("fixture did not become ready") from None


def fixture(work, binary, config, cohort, delay):
    subprocess.run([binary, "-setup"], cwd=work, check=True, capture_output=True)
    graph = adjacency(config["edges"])
    neighbors = {node: graph[node] & cohort for node in cohort}
    nonisolated = {node for node, peers in neighbors.items() if peers}
    net = NodeNetwork(["-hop-delay", f"{delay}ms"])
    ready = set()
    startup_deadline = time.monotonic() + 30

    def startup():
        node, line, _ = read_until(net, startup_deadline)
        if line.startswith("Address: "):
            net.addresses[node] = line.removeprefix("Address: ")
        if line == "Ready":
            ready.add(node)

    try:
        for node in config["start_order"]:
            if node not in cohort:
                continue
            peers = [address for peer, address in net.addresses.items()
                     if peer in neighbors[node]]
            net._launch_node(binary, work, node, peers, 1, observe=True)
            while node not in net.addresses:
                startup()
        while ready != nonisolated:
            startup()
        time.sleep(WARMUP_SECONDS)
        net.send_event("SNAPSHOT", sorted(nonisolated))
        peer_names = {address.rsplit("/", 1)[1]: node for node, address in net.addresses.items()}
        checked = set()
        snapshot_deadline = time.monotonic() + 5
        while checked != nonisolated:
            node, line, _ = read_until(net, snapshot_deadline)
            if line.startswith("Snapshot: "):
                snapshot = json.loads(line.removeprefix("Snapshot: "))
                for field in ("direct", "topic"):
                    assert {peer_names[peer] for peer in snapshot[field]} == neighbors[node]
                checked.add(node)
        event = "availability-" + uuid.uuid4().hex
        started = time.monotonic()
        publish_epoch = time.time_ns() + 300_000_000
        deadline = started + 0.300 + 5.0
        dispatch = [node for node in config["dispatch_order"] if node in cohort]
        net.send_event(f"{event} {publish_epoch}", dispatch)
        reached = set()
        while len(reached) < len(cohort):
            try:
                node, line, arrival = net._receive_until(deadline)
            except queue.Empty:
                break
            if arrival <= deadline and line.startswith(f"Quorum reached: {event} | "):
                signers = set(line.split(" | ", 1)[1].split())
                assert len(signers) == 13 and signers <= cohort
                reached.add(node)
        return eligible_count(neighbors), len(reached), len(cohort - nonisolated)
    finally:
        net.stop()


def layout_config(seed, layout):
    """The wiring and orders that observe.collect uses for this seed."""
    return {"edges": sorted(map(list, make_edges(seed, layout, 4))),
            "start_order": shuffle(seed, "start", NODE_IDS),
            "dispatch_order": shuffle(seed, "dispatch", NODE_IDS)}


def run_pilot(output, folder):
    binary = folder / "honest-peer"
    subprocess.run(["go", "build", "-o", str(binary), "."], cwd=ROOT, check=True)
    with output.open("x", newline="") as handle:
        log = csv.writer(handle)
        log.writerow(["seed", "layout", "absent", "delay_ms", "structurally_eligible",
                      "reached_quorum", "isolated_at_start"])
        # Consecutive seeds, new draw independent of topology, same draw across all four cells.
        for seed in range(561000, 561008):
            cohort = set(random.Random(f"availability-pilot-v1/{seed}").sample(list(NODE_IDS), 13))
            cells = [(layout, delay, 6) for layout in ("ring", "rewired") for delay in (0, 30)]
            if seed == 561000:
                cells.extend((layout, 0, 0) for layout in ("ring", "rewired"))
            random.Random(f"pilot-order/{seed}").shuffle(cells)
            for layout, delay, absent in cells:
                config = layout_config(seed, layout)
                with tempfile.TemporaryDirectory(dir=folder) as work:
                    result = fixture(Path(work), binary, config, cohort if absent else set(NODE_IDS), delay)
                log.writerow([seed, layout, absent, delay, *result])
                handle.flush()
            print(f"Completed paired seed {seed}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new CSV file for run-level results")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="quorum-cohorts-") as folder:
        run_pilot(args.output, Path(folder))


if __name__ == "__main__":
    main()
