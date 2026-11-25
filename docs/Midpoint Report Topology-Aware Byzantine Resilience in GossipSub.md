**Project member:** Kabuto Okajima Diaz Zazueta

### Project objective
This project asks whether an attacker can disrupt GossipSub more effectively by using partial topology information to choose which nodes to compromise, compared with choosing nodes at random. I use the bridge-inspired **19-node, 13-signature model** from the [original proposal](https://gist.github.com/kabuto-okajima/869bd727b4b6dbf13b91991a3a320820).

### Work completed
https://github.com/kabuto-okajima/5610_term_project

The [prototype demonstration video](https://github.com/kabuto-okajima/5610_term_project/blob/main/demo1.gif) shows three nodes forming a 2-of-3 quorum through GossipSub message exchange. It demonstrates the signature-collection process on a small network before moving to the 19-node setup.

The Go/libp2p code now supports 19 nodes with a 13-of-19 quorum. Each node acts as both peer and signer and reaches quorum after collecting valid signatures from 13 distinct authorized signers for the same event.
The signature-counting tests pass, covering duplicates, unknown signers, modified events, and invalid signatures. The saved 19-node baseline still needs independent verification.

A Python launcher starts the nodes, waits until they have subscribed, sends an event, records measurements in CSV, and shuts the nodes down. The nodes currently run as separate processes on one machine, with all-to-all transport connections and default GossipSub mesh settings. The launcher sends the event directly to every node, so the experiment measures how signatures spread afterward and how long nodes take to collect a quorum.

### Preliminary baseline results
I evaluated one baseline event. **19/19 nodes** reported quorum within five seconds, with a median observed latency of **25.150 ms** (range: **21.506–29.478 ms**). This includes time spent sending the event from the launcher and reporting the results. These measurements come from individual nodes in one local run. I still need to check how this run was produced and how its latency was measured.

### Planned evaluation
Compromised nodes will withhold their own signatures, drop messages they would normally forward, or do both. I will assume that they cannot forge signatures from honest nodes.

I will compare three ways of choosing which nodes to compromise:
- Random selection: choose nodes without using topology information.
- Local selection: choose nodes using what a compromised peer can observe.
- Global selection: choose nodes using the recorded full mesh.

I still need to decide how long to observe the network and what rule to use for choosing targets.

I will compare these three strategies with an honest baseline, using 1, 2, 4, 6, and 7 compromised nodes. For each comparison, I will keep the initial topology, mesh settings, workload, attack duration, and five-second deadline the same. I will repeat the experiments in Linux and record the configurations and random seeds. Pilot runs will help me choose the number of trials. After the first controlled comparison, I will test different topologies and mesh degrees.

I will measure:
- Quorum success: the fraction of events where at least one honest node reaches quorum within the deadline, and the fraction of honest nodes that reach quorum for each event.
- Quorum latency: the time from when the launcher starts sending the event until each successful honest node reports quorum. This includes input and reporting overhead. I will report P50/P95/P99 if there are enough trials to support them, and report timeouts separately.
- Topology coverage: the fraction of actual mesh links the attacker discovers. I will check this against timestamped records of the full mesh.
- Signature delivery: the fraction of honest signatures each honest node receives within the deadline. The arrival times will help explain quorum failures.

If time allows, I will also measure recovery time and communication overhead.

### Remaining work

| Period | Work |
| --- | --- |
| Nov 12–18 | Verify the baseline and timing; add connection controls, mesh logging, and fault behaviors. |
| Nov 19–25 | Run pilot tests and repeated comparisons in Linux; analyze success, latency, and topology coverage. |
| Nov 26–Dec 1 | Finish the primary comparisons, figures, and presentation. |
| Dec 2–15 | Check that the experiments can be reproduced and complete the final report. |

I will provide the source code, experiment configurations, result files and traces, analysis scripts and figures, and instructions for repeating the experiments.

### Potential roadblocks and mitigation
**Time and scope.** If setting up measurements or the Linux environment takes longer than planned, I will test fewer parameter settings and collect fewer secondary metrics. I will keep the baseline, all three strategy comparisons, and repeated trials.

### Acknowledgment
I used OpenAI Codex to help write the project code and to draft this report.
