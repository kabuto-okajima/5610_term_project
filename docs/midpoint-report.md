# Midpoint Report: Topology-Aware Byzantine Resilience in GossipSub

**Project member:** Kabuto Okajima Diaz Zazueta

## Project objective
Proposed Project: https://gist.github.com/kabuto-okajima/869bd727b4b6dbf13b91991a3a320820

This project investigates whether partial topology knowledge enables compromised GossipSub nodes to disrupt signature quorum formation more effectively than randomly selected compromised nodes. Since the proposal, I have refined the focus from link-failure placement to topology-informed node compromise, while retaining quorum availability as the application-level outcome.

## Work completed

The [prototype demonstration video](../demo1.mov) provides a visual introduction to the implementation. Development progressed from message exchange between two nodes and through a three-node chain to collecting a small quorum using verified signatures.

The current Go/libp2p implementation supports **19 nodes with a 13-of-19 quorum**: each node acts as both a peer and a signer, and reaches quorum after collecting valid signatures from 13 distinct authorized signers for the same event. Correctness tests cover duplicate signatures, unknown signers, modified events, and invalid signatures.

A Python launcher automates node startup, waits for subscriptions, dispatches an event, and records per-node quorum success and observed latency in CSV format. This provides the infrastructure for baseline validation and subsequent attack experiments.

## Remaining work

1. Run and verify the honest 19-node baseline, including the latency measurement procedure, before collecting repeated measurements.
2. Control network connections and record each node's local GossipSub mesh observations to establish what topology information an attacker can obtain.
3. Implement signature withholding and message dropping, and validate their effects separately.
4. Compare random, locally informed, and globally informed compromise at equal budgets. Repeat experiments in Linux and analyze quorum success rate and latency.

## Potential roadblocks and mitigation

**Topology visibility and mesh changes.** Transport connections and the active GossipSub mesh represent different relationships, and mesh membership can change during an experiment. I will distinguish these relationships in the instrumentation and record mesh changes when interpreting attack effectiveness.

**Separating signature loss from dissemination failure.** Seven withholding signers leave only 12 available signatures, making a 13-of-19 quorum impossible. I will use this case as a correctness check and study smaller compromise budgets to investigate whether network position causes additional quorum failures.

**Experimental scope.** Comparing many topologies, mesh settings, and compromise budgets may exceed the remaining time. I will prioritize repeatable comparisons in one controlled configuration, using quorum success and latency as the primary metrics, before expanding the experiment matrix.
