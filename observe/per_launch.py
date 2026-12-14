"""Per-launch confirmed halts for the outage evaluation in observe.attack.

observe.attack pools its counts across launches. This script repeats the same evaluation with the
same random draws (one generator per results directory, seeded once, launches in directory order)
and keeps each launch's count, so the pooled totals match cut-sweep.json exactly.

Output: {observer count: {topology: [[launch, confirmed halts, evaluations], ...]}}

Usage (from the repository root):
  python3 -m observe.per_launch observe/results/E-aligned-delay30 4 10 > observe/results/cut-per-launch.json
"""
import itertools
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

from observe.attack import adjacency_of, halt, min_halt_cut, neighbour_masks
from observe.estimate import NODES, estimate_edges, estimate_ring, load_run, nominal_delta, run_dirs, topology


def per_launch(results_dir, recon_k, samples=80, seed=0):
    rng = random.Random(seed)
    out = defaultdict(list)
    for run in run_dirs(results_dir):
        adjacency, traces, config = load_run(run)
        if config["degree"] == 2:
            estimates = {o: estimate_ring(adjacency[o], o, traces[o]) for o in NODES}
        else:
            delta = nominal_delta(config)
            estimates = {o: estimate_edges(adjacency[o], o, traces[o], delta)["O2"] for o in NODES}
        true_masks = neighbour_masks(adjacency)
        min_halt_cut(true_masks)  # observe.attack computes it here too; no random draws involved
        combos = list(itertools.combinations(NODES, recon_k))
        if samples and len(combos) > samples:
            combos = rng.sample(combos, samples)
        confirmed = 0
        for recon in combos:
            outcome = halt(true_masks, adjacency_of(set().union(*(estimates[o] for o in recon))))
            confirmed += bool(outcome and outcome[1])
        out[topology(config)].append([run.name, confirmed, len(combos)])
    return out


def main():
    results_dir = Path(sys.argv[1])
    print(json.dumps({k: per_launch(results_dir, int(k)) for k in sys.argv[2:]}, indent=1))


if __name__ == "__main__":
    main()
