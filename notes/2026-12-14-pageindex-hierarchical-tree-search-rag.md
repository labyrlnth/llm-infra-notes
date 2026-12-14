# PageIndex & Hierarchical Tree Search — Systems Trade-offs in Agentic RAG

*Depth marker: skimmed / systems trade-off notes. Topic: PageIndex and hierarchical tree-structured agentic search (RAG).*

## One-Line Takeaway

Hierarchical tree search (such as PageIndex) is conceptually intuitive—treating the LLM as the "brain" navigating a table of contents rather than blindly matching chunked vectors—and only became practical as reasoning models matured, though its production reliability and latency hinge heavily on upstream tree quality and the breadth-vs-depth trade-off.

## Why Now (Timing & Model Capability)

The core idea of navigating a document hierarchy is intuitive, but earlier models lacked reliable multi-step reasoning to traverse directories, judge branch relevance, and jump across sections accurately. Meanwhile, standard fixed-size chunking breaks down on long structured documents (such as 10-K filings, contracts, and technical specs) by splitting tables and severing cross-references.

## Core Engineering Mechanics (Beyond the Simple Idea)

- **Vectorless, structure-preserving tree index:** Represents a document as a JSON hierarchy containing page ranges and node summaries, enabling explicit page/section attribution and multi-hop traversal.
- **Robust tree construction:** Uses dynamic node splitting based on page/token thresholds, sliding-window tree construction for documents without a native table of contents, and self-healing verification to reconcile physical PDF page numbers against printed page offsets.
- **Visual page / zoom inspection:** Falls back to inspecting page images for complex tables and layouts where plain-text or OCR extraction mangles 2D structure.

## Key Systems Trade-Offs & Failure Modes

- **Garbage In, Garbage Out (GIGO) at index time:** If the upstream directory tree has inaccurate section boundaries, weak summaries, or misaligned page ranges, the LLM compounds those errors during downstream traversal.
- **Breadth vs. depth (context bloat vs. serial latency):** Every level of traversal requires an LLM decision step. Making the tree too wide stuffs too many sibling candidates into the prompt (context bloat, token cost, and selection noise); making it too deep adds serial LLM round-trips (end-to-end latency and cumulative token burn).
- **Hybrid production placement:** Multi-turn tree search is far slower and more token-heavy than millisecond HNSW or BM25 retrieval. In production, it fits better as a high-precision "deep-read" layer after coarse filtering rather than a brute-force search across tens of thousands of documents.

## Open Question

- Where does the practical sweet spot sit between shallower/wider trees versus deeper/narrower hierarchies on real-world long documents?

## Suggested Follow-Up Directions (AI Study Pointers)

*Note: The directions below are AI-suggested study pointers for future reading and labs, not conclusions or plans I have verified yet.*

- **Mini-benchmark on a real long PDF (e.g., a 10-K):** Measure end-to-end latency, total tokens, and answer accuracy across different tree branching factors (shallow/wide vs. deep/narrow), and check how much prefix caching amortizes repeated traversal prompts.
- **Comparing retrieval paradigms:** Contrast hierarchical tree search against BM25/keyword retrieval and vector search as part of the memory/retrieval experiment noted in [Day 0: Interviewing Myself on Agent Implementation](2026-12-14-day-0-agent-implementation-interview.md).
