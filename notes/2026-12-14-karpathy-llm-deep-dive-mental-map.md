# Deep Dive into LLMs like ChatGPT — High-Level Stack, Lifecycle & Intuition

*Depth marker: skimmed / high-level mental map. Source: Andrej Karpathy, "Deep Dive into LLMs like ChatGPT". This note records my current high-level takeaways without forcing deeper reflections before hands-on work.*

## One-Line Takeaway

Karpathy's "Deep Dive into LLMs like ChatGPT" builds a clean high-level mental model of the LM stack—treating the base model as a next-token probability predictor driving token generation, separating imitation (fine-tuning/SFT) from exploration and discovery (reinforcement learning, as in AlphaGo), and giving me a clear map of where each component belongs.

## Key Points

- **High-level LM stack & token generation:** Viewing the core model as a probability predictor over next tokens clarifies that generation, context management, and tool orchestration all happen around a step-by-step token loop.
- **Lifecycle & core distinction (Pre-training → Fine-tuning/SFT → RL):** Pre-training builds broad base capabilities; fine-tuning/SFT shapes behavior largely by imitating demonstrations; reinforcement learning lets the system explore and discover strategies through feedback rather than merely copying examples—similar to how RL allowed AlphaGo to find moves beyond human conventions.
- **Component placement intuition:** Having this high-level map makes it much easier to locate where different pieces sit across the training lifecycle, serving/runtime, and agentic execution layers as I explore further.

## Suggested Follow-Up Directions (AI Study Pointers)

*Note: The directions below are AI-suggested study pointers for future reading and labs, not insights or open questions I have formed independently yet.*

- **Serving & the token loop:** How prefix/KV caching and batching interact with step-by-step token generation at inference time.
- **Runtime vs. model boundaries:** Given a next-token predictor at the core, which deterministic responsibilities (state, retries, tool boundaries, verification) belong in the external agent runtime (related: [Day 0: Interviewing Myself on Agent Implementation](2026-12-14-day-0-agent-implementation-interview.md)).
- **RL rollout vs. online inference:** How post-training RL rollout workloads differ from standard production serving in resource bottlenecks and scheduling.
