# Approaching LLM & Agent Infra from Enterprise Cloud Systems

A personal learning log, mental-model journal, and reflection repo by an engineer with **10 years of experience building enterprise-grade cloud products and distributed systems**, exploring **LLM and Agent infrastructure**—from a systems and engineering perspective rather than ML math.

## Why This Repo Exists

For me, LLMs and agents represent a **completely different area** in many ways: probabilistic outputs, multi-turn context dynamics, model post-training, and agentic execution loops look quite different from traditional enterprise cloud services.

Yet when you look beneath the surface, the systems fundamentals feel closely related—state and caching, concurrency and tail latency, isolation and security boundaries, routing, observability, and cost/capacity trade-offs.

This repo is not a comprehensive tutorial or a link collection. It is a running personal memo and reflection log of how I approach LLM and Agent infrastructure from an enterprise cloud systems background:
- What bottlenecks a mechanism actually addresses, and what **trade-offs** it introduces;
- Where my existing distributed/cloud systems intuition carries over—and where new assumptions are needed;
- How my mental models evolve and get corrected as I learn.

## My Angle: Systems & Infra, Not ML Math

I focus on **how systems behave, scale, fail, and trade off resources**, rather than mathematical proofs or model-training theory:
- **Bottlenecks and trade-offs**: compute, memory/storage bandwidth, network/I/O, latency, and cost.
- **Clear boundaries & scalability**: clean abstractions, isolation, failure handling, and avoiding brittle glue.
- **Honest depth markers**: distinguishing light skimming/map-building from hands-on experiments and deeper dives.

## Core Areas I'm Exploring

- **Big-picture map**: pre-training, post-training (SFT / RL), and how the serving stack fits together.
- **Inference & state**: prefix/KV caching, context construction, structured/constrained decoding, and latency/throughput trade-offs.
- **Agent runtime & enterprise guardrails**: agent loops, context/memory management, tool boundaries, sandboxing, isolation, and evaluation.
- **Distributed & RL systems**: multi-node/MoE bottlenecks and online RL rollout/training dynamics as my exploration expands.

## How This Repo Is Structured

- `README.md`: The backbone—why I'm keeping this log, how I frame problems, and what I'm focusing on.
- [`BRAIN_DUMP.md`](BRAIN_DUMP.md): A living snapshot of my current learning state—knowns, unknowns, and context for AI agents advising what to explore next.
- `notes/`: Concise takeaways, comparisons, and personal reflections—often drafted with AI assistance and edited with my own feedback and pushback.
- `labs/` *(optional supplements)*: Small scripts, prototypes, or experiments built to test a mechanism or verify an engineering trade-off.

## Notes

- `[Big-picture map · Deep read]` [JEPA & Platonic Representations: The Essence](notes/2026-12-17-jepa-platonic-representations.md) — Balestriero & LeCun (`arXiv:2610.39302`): good vs. bad views, NTP's 42x pairing-free tax, encoding vs. decoding trade-offs, and why paired-observation supply is a data-infra bottleneck.
- `[Agent runtime · Lab]` [Lab 2: Multimodal Chart-Reflection Pipeline — Fixed DAG vs. ReAct Loop, Visual Grounding & Open-Loop Regressions](notes/2026-12-15-lab-2-multimodal-chart-reflection.md) · [code & trace](labs/02-chart-reflection-agent/) — deterministic 4-step multimodal reflection workflow (`gemini-3.5-flash-lite` → `gemini-3.8-flash`), V1 vs. V2 chart comparison, asymmetric latency/token skew, 0% cross-model prefix caching, and why 1-pass open-loop reflection can introduce layout regressions.
- `[Agent runtime · Lab]` [Lab 1: Watching a Hand-Rolled Coding Agent Fix a Token Bucket — Live Exchange, Failure Modes & Trade-Offs](notes/2026-12-14-lab-1-minimal-coding-agent-loop.md) · [code & trace](labs/01-minimal-coding-agent/) — zero-dependency Gemini coding-agent loop, real 12-step wire exchange, transient 503 retries, `thoughtSignature` mechanics, constrained tool calling, and loop-detector/verifier trade-offs.
- `[Agent runtime · Skimmed]` [PageIndex & Hierarchical Tree Search — Systems Trade-offs in Agentic RAG](notes/2026-12-14-pageindex-hierarchical-tree-search-rag.md) — why tree-structured agentic search works now, index-time GIGO, breadth-vs-depth latency/context trade-offs, and hybrid production placement.
- `[Big-picture map · Skimmed]` [makemore Part 1 — Bigram Lookup vs. Neural Net & Expressiveness](notes/2026-12-14-karpathy-makemore-part-1-bigram.md) — bigram counting/lookup vs. single-layer neural net alignment, combinatorial blowup vs. gradient-based expressiveness, and an honest boundary on ML intuition.
- `[Big-picture map · Skimmed]` [Deep Dive into LLMs like ChatGPT — High-Level Stack, Lifecycle & Intuition](notes/2026-12-14-karpathy-llm-deep-dive-mental-map.md) — high-level LM stack, next-token loop, and Pre-training → SFT (imitation) → RL (exploration) mental map.
- `[Agent runtime · Concept]` [Day 0: Interviewing Myself on Agent Implementation](notes/2026-12-14-day-0-agent-implementation-interview.md) — where enterprise control-plane intuition transfers to agent loops, context, memory, tools, and eval, and where it does not.

## Note

This is a living personal log—earlier takeaways may be revised as my understanding deepens. Everything here reflects public materials and personal exploration, with no internal company details or sensitive information.
