# Approaching LLM & Agent Infra from Enterprise Cloud Systems

A personal learning log, mental-model journal, and reflection repo by an engineer with **10 years of experience building enterprise-grade cloud products and distributed systems**, exploring **LLM and Agent infrastructure**—from a systems and engineering perspective rather than ML math.

## Why This Repo Exists

For me, LLMs and agents represent a **completely different area** in many ways: probabilistic outputs, multi-turn context dynamics, model post-training, and agentic execution loops look quite different from traditional enterprise cloud services.

Yet when you look beneath the surface, the systems fundamentals feel closely related—state and caching, concurrency and tail latency, isolation and security boundaries, routing, observability, and cost/capacity trade-offs[cite: 2, 5, 9].

This repo is not a comprehensive tutorial or a link collection. It is a running personal memo and reflection log of how I approach LLM and Agent infrastructure from an enterprise cloud systems background:
- What bottlenecks a mechanism actually addresses, and what **trade-offs** it introduces[cite: 2, 4];
- Where my existing distributed/cloud systems intuition carries over—and where new assumptions are needed[cite: 2, 5];
- How my mental models evolve and get corrected as I learn[cite: 2].

## My Angle: Systems & Infra, Not ML Math

I focus on **how systems behave, scale, fail, and trade off resources**, rather than mathematical proofs or model-training theory[cite: 2, 4]:
- **Bottlenecks & trade-offs**: compute, memory/storage bandwidth, network/I/O, latency, and cost[cite: 2, 4].
- **Clear boundaries & scalability**: clean abstractions, isolation, failure handling, and avoiding brittle glue[cite: 2, 4, 9].
- **Honest depth markers**: distinguishing light skimming/map-building from hands-on experiments and deeper dives[cite: 2, 4].

## Core Areas I'm Exploring

- **Big-picture map**: pre-training, post-training (SFT / RL), and how the serving stack fits together[cite: 2, 10, 11].
- **Inference & state**: prefix/KV caching, context construction, structured/constrained decoding, and latency/throughput trade-offs[cite: 1, 2, 8, 9].
- **Agent runtime & enterprise guardrails**: agent loops, context/memory management, tool boundaries, sandboxing, isolation, and evaluation[cite: 1, 5, 6, 9].
- **Distributed & RL systems**: multi-node/MoE bottlenecks and online RL rollout/training dynamics as my exploration expands[cite: 2].

## How This Repo Is Structured

- `README.md`: The backbone—why I'm keeping this log, how I frame problems, and what I'm focusing on[cite: 2].
- `notes/`: Concise takeaways, comparisons, and personal reflections—often drafted with AI assistance and edited with my own feedback and pushback.
- `labs/` *(optional supplements)*: Small scripts, prototypes, or experiments built to test a mechanism or verify an engineering trade-off[cite: 2, 9].

## Note

This is a living personal log—earlier takeaways may be revised as my understanding deepens[cite: 2]. Everything here reflects public materials and personal exploration, with no internal company details or sensitive information[cite: 2].
