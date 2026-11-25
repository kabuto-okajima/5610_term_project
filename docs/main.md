# Topology-Aware Byzantine Resilience in GossipSub

### Motivation

A compromised GossipSub node may expose partial network topology information, potentially enabling more effective attacks against message dissemination.
This project investigates whether topology knowledge increases the impact of compromised peers on message dissemination and quorum formation in a GossipSub network.

### Research Questions

1. What topology information can a single compromised GossipSub node obtain?
2. Does partial topology knowledge enable more effective attacks against quorum formation than random compromise?
3. How do the number of compromised nodes, mesh degree, and network topology affect quorum latency, success rate, and network resilience?

### Methodology
- **Testbed:** Go, libp2p, GossipSub in an isolated Linux environment.
- **Network:** 19 nodes with a 13-of-19 quorum.
- **Attack:** A compromised node neither contributes a valid signature nor reliably forwards messages.
- **Compromise levels:** 0, 1, 2, 4, 6, 7 nodes. (7 should have the result of 0% quorum success)
- **Attacker strategies:**
  - Random node compromise.
  - Topology-informed compromise using locally discovered information.
  - Global topology-aware compromise (upper-bound baseline).
- **Configurations:** Different mesh degrees and network topologies.

> When the network employs 13-of-19 quorum, it needs to wait for at lest 13 nodes. So, if Eve wants to corrupt the network, she would need 7 node compromises.
> However, it may only need fewer nodes depending on the network configuration. This project will investigate this hypothesis.

### Evaluation Metrics
- Quorum latency (P50/P95/P99).
- Quorum success rate within a fixed deadline.
- Topology information coverage.
- Message delivery latency and success rate.
- Network recovery time.
- Communication overhead.

### Expected Contribution
Quantify how partial topology knowledge and increasing Byzantine node compromise affect quorum latency and success in GossipSub networks. Evaluate how network topology, mesh degree, and dynamic mesh maintenance influence the effectiveness of these attacks.
