# makemore Part 1 — Bigram Lookup vs. Neural Net & Expressiveness

*Depth marker: skimmed / initial mental model. Source: Andrej Karpathy, "The spelled-out intro to language modeling: building makemore" (Part 1). This note captures my current high-level takeaways without forcing deeper ML intuition before moving forward.*

## One-Line Takeaway

Karpathy's `makemore` Part 1 shows that a character-level bigram model built via statistical counting/lookup and a single-layer neural network are mathematically aligned, while clarifying why neural networks + gradient descent scale expressiveness far better as combinations grow—even though I do not yet have full intuition for why this architecture works and am intentionally not over-investing in that question right now.

## Key Points

- **Statistical lookup vs. neural network equivalence:** Counting character transitions and normalizing probabilities versus training a single-layer neural network with gradient descent solve the same next-character prediction framing at a basic level.
- **Combinatorial blowup vs. gradient-based expressiveness:** Explicit lookup tables blow up quickly as context and combinations expand, whereas framing learning as gradient descent over continuous parameters provides far greater expressiveness and flexibility.
- **Honest boundary on architecture intuition:** Neural networks have a long history, and I still lack strong intuition for *why* this specific architecture is so effective. For my current infra-focused goal, there is neither an easy path nor a practical need to over-analyze that before moving on.

## Suggested Follow-Up Directions (AI Study Pointers)

*Note: The directions below are AI-suggested study pointers for future reading and labs, not insights or open questions I have formed independently yet.*

- **Moving past bigrams (`makemore` Part 2 / MLP):** Look at how embeddings + a small MLP handle multi-token context without the lookup table exploding combinatorially.
- **Connecting to inference/serving infra:** Relate the matrix-multiply + softmax logit step to why large vocabularies, KV cache memory bandwidth, and batching dominate LLM serving costs (related: [Deep Dive into LLMs like ChatGPT](2026-12-14-karpathy-llm-deep-dive-mental-map.md)).
- **Practical PyTorch/tensor mechanics:** Keep a light eye on broadcasting and tensor-shape pitfalls as a baseline debugging skill when reading serving or training code later.
