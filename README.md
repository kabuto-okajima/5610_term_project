# GossipSub quorum experiment

Requires Go 1.24.3 or later and Python 3. Run:

```sh
python3 run.py
```

Use `python3 run.py --neighbors 4` to connect each node to its two nearest neighbors on each side of the A–S ring. The option accepts even totals from 2 to 18 and defaults to 18 (full connectivity).

The launcher connects 19 local nodes, waits for subscriptions, warms up for 2 seconds, then sends one event. Quorum requires 13 distinct verified signatures; the deadline is 5 seconds.

One CSV in `results/` contains `node`, `success`, and `latency_ms`. Latency runs from launcher dispatch to observing each node's quorum report, including input and reporting overhead. Timeouts have an empty latency field.

The executable and fresh signing keys are temporary. All nodes stop afterward. Existing `keys/` is untouched.

`main.go` runs a node, `signatures.go` verifies and counts signatures, and `run.py` launches and measures the experiment. Check correctness with `go test ./...`.
