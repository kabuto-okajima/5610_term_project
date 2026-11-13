"""Run one honest 19-node experiment and record observed quorum latency."""

import csv
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time
import uuid

NAMES = "ABCDEFGHIJKLMNOPQRS"
DEADLINE = 5


def read_output(name, process, output):
    with process.stdout:
        for line in process.stdout:
            output.put((name, line.rstrip("\n"), time.monotonic()))
    output.put((name, None, time.monotonic()))


def main():
    source = Path(__file__).resolve().parent
    output = queue.Queue()
    processes, addresses, last_lines = {}, {}, {}
    ready = set()

    def receive(timeout):
        name, line, received = output.get(timeout=max(0, timeout))
        if line is None:
            raise RuntimeError(f"Node {name} exited: {last_lines.get(name, '')}")
        last_lines[name] = line
        if line.startswith("Address: "):
            addresses[name] = line.removeprefix("Address: ")
        elif line == "Ready":
            ready.add(name)
        return name, line, received

    with tempfile.TemporaryDirectory(prefix="gossipsub-") as directory:
        binary = str(Path(directory) / "node")
        subprocess.run(["go", "build", "-o", binary, "."], cwd=source, check=True)
        subprocess.run([binary, "-setup"], cwd=directory, check=True)
        try:
            startup_end = time.monotonic() + 30
            for name in NAMES:
                command = [binary, "-id", name]
                for address in addresses.values():
                    command += ["-peer", address]
                process = subprocess.Popen(
                    command, cwd=directory, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                )
                processes[name] = process
                threading.Thread(target=read_output, args=(name, process, output), daemon=True).start()
                while name not in addresses:
                    receive(startup_end - time.monotonic())
            while len(ready) < len(NAMES):
                receive(startup_end - time.monotonic())
            print("19 nodes ready; warming up for 2 seconds.", flush=True)
            time.sleep(2)

            event = "event-" + uuid.uuid4().hex
            latencies = {}
            started = time.monotonic()
            for process in processes.values():
                process.stdin.write(event + "\n")
                process.stdin.flush()
            while len(latencies) < len(NAMES):
                try:
                    name, line, received = receive(started + DEADLINE - time.monotonic())
                except queue.Empty:
                    break
                if line == "Quorum reached: " + event and received <= started + DEADLINE:
                    latencies.setdefault(name, (received - started) * 1000)

            results = source / "results"
            results.mkdir(exist_ok=True)
            path = results / f"{event}.csv"
            with path.open("x", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["node", "success", "latency_ms"])
                for name in NAMES:
                    latency = f"{latencies[name]:.3f}" if name in latencies else ""
                    writer.writerow([name, name in latencies, latency])
            print(f"{len(latencies)}/19 nodes reached quorum. Results: {path}", flush=True)
        except queue.Empty:
            raise RuntimeError("Timed out waiting for node subscriptions") from None
        finally:
            for process in processes.values():
                if process.poll() is None:
                    process.terminate()
            for process in processes.values():
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                process.stdin.close()


if __name__ == "__main__":
    main()
