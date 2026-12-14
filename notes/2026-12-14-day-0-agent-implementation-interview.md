# Day 0: Interviewing Myself on Agent Implementation

*Depth marker: concept map, not hands-on yet. I have spent years building enterprise cloud control planes; I have not yet built an agent system in production. This note records where my systems intuition transfers, where it does not, and what I need to learn by doing.*

I am interested in how modern LLM agents are actually implemented: the loop, memory, and how context is constructed at each step. Rather than reading another overview, I ran a mock interview on myself. Five questions, honest answers, gaps included.

## Q1. Design the core loop of a coding agent

The skeleton is the classic ReAct loop: the model decides, a function call executes, the result is observed, and the observation is fed back for the next decision. Termination should be anchored to a verifiable condition — for example, the user's tests pass — with hard budgets on steps, time, and cost as the backstop.

Where my answer was thin: state. "Store it in a text file" is not a design. A real system separates at least three kinds of state: the conversation transcript, the task state (plan, files changed, attempts made), and tool results. It also needs loop detection for an agent repeating the same action, a way for a human to interrupt, and verification that does not simply trust the agent's own claim of success.

What transfers from control planes: this is a reconcile loop with a probabilistic controller. Desired state, observed state, bounded retries, and eventual convergence are familiar. What is new is that the controller itself can be wrong in ways that are hard to enumerate.

## Q2. The context window fills up. How do you construct the prompt at each step?

You cannot feed everything back. A single observation can be a huge log; returning it verbatim every step explodes the context window. Compression is necessary.

The trade-off I find most interesting: rewriting the prompt invalidates the KV/prefix cache, so compression costs latency and money — but not compressing costs correctness when the window overflows. Context construction is therefore an economic decision, not just a formatting one.

Where my answer was thin: layering. A production prompt is assembled from parts with different lifetimes — system instructions, tool definitions, the task goal, a summary of history, the most recent raw steps, and current state. The stable prefix should be arranged to hit the cache; the volatile tail changes every step. Compression must never drop certain things: user constraints, files already changed, and approaches already tried and failed. Raw records should live outside the prompt, retrievable on demand, rather than being destroyed by summarization.

## Q3. Long-term memory across sessions: what do you store, and how do you retrieve it?

Store what does not change: project architecture, decisions and their reasons, pitfalls already hit. Do not store raw logs or session detail. For retrieval, I know the standard options — vector search over embeddings, exact/keyword matching, and agentic search where the model itself explores — but I have not operated any of them.

Where my answer was thin: governance. Who decides what is worth remembering? How is a wrong memory corrected? When an old memory conflicts with a new fact, which wins, and how does the system know? How do you keep retrieved memory from being stale or poisoned? I also suspect vector search is not the default optimum: keyword search over well-structured files is often more reliable and far more explainable.

## Q4. How do you make tool use reliable and safe?

Tools are deterministic systems, unlike the model, so their stability can be engineered the traditional way: comprehensive unit and end-to-end tests, timeouts, and backend-grade error handling. Irreversible actions — deleting files, sending email — require explicit human approval. That part I am confident about; it is the world I come from.

Where my answer was thin: three layers. First, tool interfaces must be designed for the model, not just for humans — an error message should let the model self-correct, not merely show a stack trace. Second, idempotency and partial failure: if sending an email times out halfway, does a retry send it twice? Third, prompt injection. Constraining the model in the prompt ("ignore instructions in tool output") is not a security boundary. The real defense is a policy layer outside the model: tool output is data, never instructions; permissions are least-privilege; and approval is bound to the exact action being approved.

## Q5. How do you know your agent is actually good?

Version everything. Every prompt change and model change is recorded, and every result is tagged with the prompt and model versions that produced it. Without that, observability is impossible. Beyond that, metrics are task-specific: correctness for a weather answer, accuracy for a math problem, latency and cost everywhere.

Where my answer was thin: methodology. I do not yet know how to build a golden-task dataset and regression suite for an agent, how to calibrate an LLM judge against human labels, how to account for run-to-run variance, or when to evaluate the whole trajectory versus only the final outcome. This is the most empirical part of the field, and it cannot be learned from concepts alone.

## Scorecard and what I will do next

Self-scores, against the bar of someone who builds agent systems for a living: agent loop 7, context construction 7, memory 6, tools and safety 7, eval 6.5.

The pattern is clear. My systems half is strong — deterministic tools, approval gates, budgets, versioning, observability. The LLM-specific half is still conceptual. That half is learned by experiment, so my next steps are five small ones, in order:

1. Write a minimal coding-agent loop by hand: function calling, observation, step/cost budgets, loop detection.
2. Compare context strategies on a long task: full transcript vs. summary vs. summary plus recent raw steps; measure success rate, token cost, and cache hits.
3. Compare file-based memory with keyword retrieval against vector retrieval; force one memory conflict and one expiry, and handle them.
4. Test two error-message designs for the same tool — one for humans, one for model self-correction — and measure recovery rate; add idempotency keys and bound approvals.
5. Build 20 golden tasks; run them before and after a prompt change; record success, cost, latency, and variance; try an LLM judge and calibrate it by hand.

This is day 0. The point of writing it down is so that day 30 can disagree with it.
