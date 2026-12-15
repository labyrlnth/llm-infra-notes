# Current Brain Dump — Knowns, Unknowns & Learning State

*Living snapshot (last updated: 2026-12-14). An honest map of current intuition vs. open gaps—maintained over time so both humans and AI agents can quickly see what is already covered and what to explore next.*

## One-Line Summary

An enterprise cloud and distributed systems engineer's current map of what has already clicked (mental models, lifecycle, serving/agent infra trade-offs), what is still fuzzy or unverified, and where to focus next.

## What I Already Have Good Intuition For (High-Level / Systems Lens)

- **Lifecycle & stack map:** Pre-training → SFT → RL (imitation vs. search/discovery, as in AlphaGo), treating the base model as a next-token probability predictor while viewing weights vs. context/KV cache as a storage vs. working-memory dynamic.
- **Core infra & systems lenses:** Bottlenecks and trade-offs (compute, memory/storage bandwidth, network/I/O, latency, cost), *The Bitter Lesson* (general search/learning vs. hardcoded priors), and scaling/slope vs. intercept intuition.
- **Serving, RAG & agent runtime boundaries:** Prefix caching / KV cache dynamics, tool calling over a 1D token stream, retrieval trade-offs (vector vs. lexical/keyword vs. structured vs. [agentic search](notes/2026-12-14-pageindex-hierarchical-tree-search-rag.md)), and enterprise agent sandbox/identity/gateway boundaries (e.g., avoiding ambient authority or credential drops on disk, BYOA vs. BYOM, headless-by-default with interactive takeover).
- **Early hands-on / foundational notes:** Initial takeaways from Karpathy's ["Deep Dive into LLMs like ChatGPT"](notes/2026-12-14-karpathy-llm-deep-dive-mental-map.md), a Day 0 self-interview on [agent implementation](notes/2026-12-14-day-0-agent-implementation-interview.md), [`makemore` Part 1](notes/2026-12-14-karpathy-makemore-part-1-bigram.md) (bigram lookup vs. single-layer net, gradient descent, softmax, broadcasting pitfalls), and [Lab 1](notes/2026-12-14-lab-1-minimal-coding-agent-loop.md) ([code](labs/01-minimal-coding-agent/)) covering native function calling wire protocol, `thoughtSignature` stateless-vs-stateful trade-offs, implicit KV prefix caching in multi-step tool loops, and real harness failure modes.

## What Is Still Fuzzy, Skimmed, or Unknown (Gaps to Probe)

- **Deeper mechanics beyond initial skimming / high-level maps:** e.g., `makemore` Part 2+ (multi-token context / MLP) and detailed inference engine internals such as vLLM / SGLang scheduling and KV cache offloading.
- **Low-level & distributed execution:** Low-level kernels, distributed training and communication bottlenecks, and RL training–inference orchestration in practice.
- **Hands-on verification vs. conceptual reasoning:** Lab 1 (minimal coding-agent loop) is complete, while deeper mini-labs and benchmarks for context-compression strategies, memory conflict/expiry, model-oriented tool error recovery, and golden-task evals remain open.

## How Another Agent Should Advise Me Next

- Anchor recommendations on a 10-year enterprise cloud / distributed systems background and an LLM/Agent Infra focus (not ML math).
- Explicitly separate high-level mental-map / skimming suggestions from hands-on mini-labs or deeper system dives.
- Point out blind spots or high-leverage next topics based on what is already covered in [this repo](README.md) vs. what remains open here.
