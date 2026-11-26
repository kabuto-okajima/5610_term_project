"""Run one honest 19-node experiment and record observed quorum latency."""

import argparse
import csv
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time
import uuid

NODE_IDS = "ABCDEFGHIJKLMNOPQRS"
STARTUP_TIMEOUT_SECONDS = 30
WARMUP_SECONDS = 2
QUORUM_TIMEOUT_SECONDS = 5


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

    def __init__(self):
        self.processes = []
        self.output = queue.Queue()
        self.last_lines = {}

    def start(self, binary, directory, neighbors):
        addresses = {}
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

        # The later node dials each ring edge once, including edges across S and A.
        for index, name in enumerate(NODE_IDS):
            peers = []
            for previous, peer in enumerate(NODE_IDS[:index]):
                gap = index - previous
                if min(gap, len(NODE_IDS) - gap) <= neighbors // 2:
                    peers.append(addresses[peer])
            self._launch_node(binary, directory, name, peers, neighbors)
            while name not in addresses:
                read_startup_message()
                print(f"name={name} ready={len(ready)}/{len(NODE_IDS)} addresses={len(addresses)}/{len(NODE_IDS)}", flush=True)
        while len(ready) < len(NODE_IDS):
            read_startup_message()

    def send_event(self, event):
        for process in self.processes:
            process.stdin.write(event + "\n")
            process.stdin.flush()

    def collect_quorum_latencies(self, event, started):
        deadline = started + QUORUM_TIMEOUT_SECONDS
        latencies = {}
        while len(latencies) < len(NODE_IDS):
            try:
                name, line, received = self._receive_until(deadline)
            except queue.Empty:
                break
            # Use the first report observed for this event before the cutoff.
            if line == f"Quorum reached: {event}" and received <= deadline:
                latencies.setdefault(name, (received - started) * 1000)
        return latencies

    def stop(self):
        # Signal all nodes before waiting for individual processes to exit.
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
        for process in self.processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdin.close()

    def _launch_node(self, binary, directory, name, peers, neighbors):
        command = [binary, "-id", name, "-ready-peers", str(neighbors)]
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
        self.processes.append(process)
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


def write_results(results, event, latencies):
    """Write one row per node, leaving latency blank for missed quorums."""
    results.mkdir(exist_ok=True)
    path = results / f"{event}.csv"
    with path.open("x", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["node", "success", "latency_ms"])
        for name in NODE_IDS:
            latency = f"{latencies[name]:.3f}" if name in latencies else ""
            writer.writerow([name, name in latencies, latency])
    return path


if __name__ == "__main__":
    main()
