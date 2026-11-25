# Implementation plan

Follow [main.md](main.md). Explain, implement, and run one small step at a time.

Keep code and documentation minimal. Use one Go program and simple functions; add files or scripts when needed.

1. **Done:** Start one local libp2p node and shut it down cleanly.
2. **Done:** Exchange GossipSub messages between two nodes, then through a three-node chain.
3. **Done:** Collect a 2-of-3 quorum using verified signatures from distinct signers.
4. **Next:** Validate the implemented 19-node, 13-signature quorum experiment and its success and latency measurements.
5. Control connections and record each node's local mesh observations.
6. Add signature withholding, then message dropping; verify their effects separately.
7. Compare random, locally informed, and globally informed compromise at equal budgets.
8. Repeat experiments in Linux and analyze results.

Seven withholding signers leave only 12 signatures, making a 13-of-19 quorum impossible.
