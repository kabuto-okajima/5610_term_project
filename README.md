# GossipSub topology inference and quorum loss

A few signers in a 19-peer go-libp2p GossipSub committee (13-of-19 quorum) infer the network wiring from the arrival times of the signatures they receive, then choose at most six absent peers that leave no connected group of 13. Each choice is checked against the recorded wiring.

## Layout

| Path | Contents |
| --- | --- |
| `main.go`, `signatures.go`, `trace.go` | Signing peer: publishes its Ed25519 signature, counts distinct signers, and logs every delivered copy |
| `run.py` | Starts the 19 peers and collects quorum reports; shared by the scripts below |
| `observe/collect.py` | Runs the three layouts and records per-copy arrival traces |
| `observe/estimate.py` | Infers links from arrival times and scores the maps (recall, precision) |
| `observe/attack.py`, `observe/per_launch.py` | Chooses outages on the maps and checks them on the recorded wiring |
| `observe/startup_check.py` | Live check that the connected-group criterion predicts quorum |
| `observe/results/` | Summary results (`sweep-*.json`, `cut-*.json`, `startup-check.csv`) |
| `figures/` | Figure scripts, the worked examples (`examples.json`), and the SVGs |
| `presentation/final-presentation.pptx` | Final presentation |

## Run

From the repository root, with Go 1.24.3+ and Python 3.10+:

```sh
python3 -m observe.collect observe/results/run30 --align-ms 300 --hop-delay-ms 30
python3 -m observe.estimate observe/results/run30
python3 -m observe.attack halt --recon 4 --samples 80 --seed 0 observe/results/run30
```

The first command runs each of the three layouts with 24 seeds and saves the traces in a new directory. Raw traces are excluded from Git.

Figures: `python3 -m figures.examples` (needs the 30 ms traces), then `python3 figures/make_figures.py`, then `python3 figures/export_pdf.py OUT_DIR PREVIEW_DIR figures/*.svg` (needs Google Chrome).

Tests: `go test ./...`
