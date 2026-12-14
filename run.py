"""Run one honest 19-node experiment and record observed quorum latency."""

import argparse
import csv
import json
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time
import uuid

NODE_IDS = "ABCDEFGHIJKLMNOPQRS"
QUORUM_SIZE = 13
STARTUP_TIMEOUT_SECONDS = 30
WARMUP_SECONDS = 2
QUORUM_TIMEOUT_SECONDS = 5


def ring_edges(order, neighbors):
    """Connect an even number of nearest neighbors around the given circle."""
    return {tuple(sorted((node, order[(i + step) % len(order)])))
            for i, node in enumerate(order) for step in range(1, neighbors // 2 + 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--neighbors", type=int, choices=range(2, len(NODE_IDS), 2), default=len(NODE_IDS) - 1,
        help="total direct neighbors per node, split equally on both sides of the ring (default: %(default)s)",
    )
    neighbors = parser.parse_args().neighbors
    project = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="gossipsub-") as directory:
        binary = prepare_run(project, directory)
        network = NodeNetwork()
        try:
            network.start(binary, directory, neighbors)
            print(f"{len(NODE_IDS)} nodes ready; warming up for {WARMUP_SECONDS} seconds.", flush=True)
            time.sleep(WARMUP_SECONDS)

            # Measure latency from dispatch to each observed quorum report.
            event = "event-" + uuid.uuid4().hex
            started = time.monotonic()
            network.send_event(event)
            latencies = network.collect_quorum_latencies(event, started)

            path = write_results(project / "results", event, latencies)
            print(f"{len(latencies)}/{len(NODE_IDS)} nodes reached quorum. Results: {path}", flush=True)
        finally:
            network.stop()


def prepare_run(project, directory):
    """Build the node binary and create fresh signing keys for this run."""
    binary = Path(directory) / "node"
    subprocess.run(["go", "build", "-o", binary, "."], cwd=project, check=True)
    subprocess.run([binary, "-setup"], cwd=directory, check=True)
    return binary


class NodeNetwork:
    """Manage the local node processes and their shared output queue."""

    def __init__(self, node_args=()):
        self.node_args = list(node_args)  # extra command-line flags for every node
        self.processes = {}
        self.output = queue.Queue()
        self.last_lines = {}
        self.addresses = {}
        self.quorum_signers = {}

    def start(self, binary, directory, neighbors, *, edges=None, start_order=NODE_IDS, observe=False):
        addresses = self.addresses
        if edges is None:
            edges = ring_edges(NODE_IDS, neighbors)
        ready = set()
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS

        def read_startup_message():
            # Any running node can report while the next one starts.
            try:
                name, line, _ = self._receive_until(deadline)
            except queue.Empty:
                raise RuntimeError("Timed out waiting for node subscriptions") from None
            if line.startswith("Address: "):
                addresses[name] = line.removeprefix("Address: ")
            elif line == "Ready":
                ready.add(name)

        # Dial each edge once, when its second endpoint starts.
        for name in start_order:
            peers = [address for peer, address in addresses.items()
                     if tuple(sorted((name, peer))) in edges]
            self._launch_node(binary, directory, name, peers, 1 if observe else neighbors, observe)
            while name not in addresses:
                read_startup_message()
        while len(ready) < len(NODE_IDS):
            read_startup_message()

    def send_event(self, event, order=None):
        if order is None:
            order = self.processes
        for name in order:
            process = self.processes[name]
            process.stdin.write(event + "\n")
            process.stdin.flush()

    def peer_snapshots(self):
        self.send_event("SNAPSHOT")
        snapshots = {}
        deadline = time.monotonic() + 5
        while len(snapshots) < len(NODE_IDS):
            name, line, _ = self._receive_until(deadline)
            if line.startswith("Snapshot: "):
                snapshots[name] = json.loads(line.removeprefix("Snapshot: "))
        return snapshots

    def collect_quorum_latencies(self, event, started):
        deadline = started + QUORUM_TIMEOUT_SECONDS
        latencies = {}
        while len(latencies) < len(NODE_IDS):
            try:
                name, line, received = self._receive_until(deadline)
            except queue.Empty:
                break
            # Use the first report observed for this event before the cutoff.
            report, sep, signers = line.partition(" | ")
            if report == f"Quorum reached: {event}" and received <= deadline:
                latencies.setdefault(name, (received - started) * 1000)
                if sep:
                    self.quorum_signers.setdefault(name, signers.split())
        return latencies

    def stop(self):
        # Signal all nodes before waiting for individual processes to exit.
        for process in self.processes.values():
            if process.poll() is None:
                process.terminate()
        for process in self.processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdin.close()

    def _launch_node(self, binary, directory, name, peers, neighbors, observe):
        command = [binary, "-id", name, "-ready-peers", str(neighbors), *self.node_args]
        if observe:
            command.append("-observe")
        for address in peers:
            command.extend(["-peer", address])
        process = subprocess.Popen(
            command,
            cwd=directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.processes[name] = process
        threading.Thread(target=self._read_output, args=(name, process), daemon=True).start()

    def _read_output(self, name, process):
        # Timestamp lines as they arrive, even if the launcher reads them later.
        with process.stdout:
            for line in process.stdout:
                self.output.put((name, line.rstrip("\n"), time.monotonic()))
        self.output.put((name, None, time.monotonic()))

    def _receive_until(self, deadline):
        remaining = max(0, deadline - time.monotonic())
        name, line, received = self.output.get(timeout=remaining)
        if line is None:
            raise RuntimeError(f"Node {name} exited: {self.last_lines.get(name, '')}")
        self.last_lines[name] = line
        return name, line, received


def write_quorums(path, latencies, signer_sets=None):
    """Write one row per receiver, with optional first-quorum membership."""
    header = ["node", "success", "latency_ms"]
    if signer_sets is not None:
        header.append("signers")
    rows = []
    for name in NODE_IDS:
        ok = name in latencies
        row = [name, ok, f"{latencies[name]:.3f}" if ok else ""]
        if signer_sets is not None:
            ids = signer_sets.get(name, [])
            expected = QUORUM_SIZE if ok else 0
            if len(ids) != expected or len(set(ids)) != expected or set(ids) - set(NODE_IDS):
                raise ValueError(f"invalid signer set at {name}: {ids}")
            row.append(" ".join(ids))
        rows.append(row)
    with path.open("x", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def write_results(results, event, latencies):
    results.mkdir(exist_ok=True)
    path = results / f"{event}.csv"
    write_quorums(path, latencies)
    return path


if __name__ == "__main__":
    main()
