# Lab 2: Multimodal Chart-Reflection Pipeline — Fixed DAG vs. ReAct Loop, Visual Grounding & Open-Loop Regressions

*Depth marker: hands-on lab. Code, harness details, & captured live run: [labs/02-chart-reflection-agent/](../labs/02-chart-reflection-agent/). Extracted from DeepLearning.AI's Agentic AI Module 2 lab (`M2_UGL_1.ipynb`) and run live against Gemini (`gemini-3.5-flash-lite` → `gemini-3.8-flash`).*

## One-Line Takeaway

Running a deterministic 4-step multimodal reflection pipeline (`Generate → Execute → Reflect → Execute`) side by side with [Lab 1's open-ended ReAct loop](2026-12-14-lab-1-minimal-coding-agent-loop.md) makes three systems trade-offs concrete: **control-plane DAGs** eliminate loop runaway and cut total tokens ~10× (at the cost of losing dynamic stopping), **rendering + vision** gives reflection real external ground truth, and **open-loop 1-pass reflection** can still ship a new visual regression (here, a legend-vs-badge collision) because nothing verifies V2.

## The Setup

- **Task:** *"Create a plot comparing Q1 coffee sales in 2024 and 2025 using the data in coffee_sales.csv."*
- **Dataset:** Synthetic vending-machine transaction log ([`fixture/coffee_sales.csv`](../labs/02-chart-reflection-agent/fixture/coffee_sales.csv), 2,365 rows across 2024–2025 and 8 drinks) matching the notebook schema (`date`, `time`, `cash_type`, `card`, `price`, `coffee_name` + derived `year`, `month`, `quarter`).
- **Model mixing:** Fast drafter (`gemini-3.5-flash-lite`) for V1 code generation; heavier multimodal reasoning model (`gemini-3.8-flash`) for visual critique + V2 code regeneration.
- **Harness:** Pure-stdlib Gemini REST client ([`llm_gemini.py`](../labs/02-chart-reflection-agent/llm_gemini.py)) supporting base64 `inlineData` image parts and bounded 5xx/429 retries, plus a 1-retry LLM error-fix fallback during code execution ([`workflow.py`](../labs/02-chart-reflection-agent/workflow.py)).

## Live Run Trace (`gemini-3.5-flash-lite` → `gemini-3.8-flash`)

Captured run artifacts: [`trace.jsonl`](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/trace.jsonl) · [`summary.json`](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/summary.json) · [`code_v1.py`](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/code_v1.py) · [`code_v2.py`](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/code_v2.py) · [`feedback.txt`](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/feedback.txt)

| Step | Action | Model | Latency | Prompt | Cached | Output | Thought | Result |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 0 | Load & prepare CSV | — | — | — | — | — | — | 2,365 rows (`datetime64` + `year`/`month`/`quarter`) |
| 1 | Generate V1 code | `gemini-3.5-flash-lite` | 4.7s | 545 | 0 | 428 | 0 | `<execute_python>` block (`code_v1.py`) |
| 2 | Execute V1 | — | — | — | — | — | — | Rendered `chart_v1.png` (100 KB, 1 attempt) |
| 3 | Reflect (`chart_v1.png` + `code_v1`) | `gemini-3.8-flash` | 117.8s | 2,012 | 0 | 1,172 | 2,153 | 1 transient HTTP 503 auto-retried; JSON feedback + `code_v2.py` |
| 4 | Execute V2 | — | — | — | — | — | — | Rendered `chart_v2.png` (155 KB, 1 attempt) |
| **Total** | **4-step DAG (`SUCCESS`)** | **2 models** | **124.1s** | **2,557** | **0 (0%)** | **1,600** | **2,153** | **6,310 total tokens** |

**Reflection feedback returned by `gemini-3.8-flash`:**
> *"The original chart lacks value labels and currency formatting, making it hard to read exact revenue figures. The default palette and visible box spines look unrefined, and showing YoY growth rates directly on the comparison would provide much deeper analytical insight."*

### Before vs. After (V1 → V2)

| V1 Draft (`gemini-3.5-flash-lite`) | V2 Refined (`gemini-3.8-flash`) |
| :---: | :---: |
| ![V1 Draft Chart](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v1.png) | ![V2 Refined Chart](../labs/02-chart-reflection-agent/sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v2.png) |

## Systems & Engineering Takeaways

### 1. Deterministic DAG vs. Open-Ended ReAct Loop (Orchestration Spectrum)

Comparing Lab 1 and Lab 2 side by side highlights the core orchestration trade-off:

| Dimension | Lab 1: Open-Ended ReAct Loop | Lab 2: Fixed Reflection Pipeline |
|---|---|---|
| Who owns control flow? | Model chooses next tool & stop point | Control plane owns the 4-step DAG |
| Runaway / loop risk | High (needed loop detector + budgets) | None (bounded 2 calls + 1 fix retry) |
| Total tokens in live run | 66,792 (12 growing turns) | 6,310 (2 stateless calls) |
| Prefix KV cache reuse | 54.3% (single model, append-only) | 0% (cross-model, stateless calls) |
| Dynamic stopping | Yes (subject to verifier gate) | No — always reflects, stops after V2 |

**Rule of thumb:** If the workflow topology is known up front, keep control flow in deterministic code and invoke LLMs as stateless workers. Reserve open-ended agent loops for tasks where the required sequence of steps genuinely depends on intermediate discoveries.

### 2. Why Reflection Worked Here: External Grounding, Not Self-Talk

Text-only "self-reflection" (asking a model to re-read its own code and critique it) often stalls or bikesheds because no new signal enters the loop. Here, **executing the plotting code and passing the rendered PNG back into the model** injects external ground truth from `matplotlib`.

Just as `run_tests` served as a deterministic correctness oracle in Lab 1, rendering + multimodal vision provides a perceptual feedback channel for visual artifacts (charts, layouts, UIs) where unit tests cannot easily assert readability.

### 3. Single-Pass Open-Loop Reflection Can Introduce Regressions

Look closely at the top-left of V2: `gemini-3.8-flash` fixed every issue in V1 (currency-formatted y-axis, bold `$` bar labels, `+62.1%` / `+43.5%` / `+42.2%` YoY callout badges, removed top/right spines), **but introduced a new layout collision**—the `Year` legend slightly overlaps the `+62.1% YoY` badge over January.

Because the pipeline is open-loop after Step 4, nothing inspects `chart_v2.png` before returning it. Single-pass reflection improves *average* output quality, not *worst-case* correctness. In production, preventing reflection regressions requires closing the loop with a bounded verification pass (e.g., `max_reflections=2` with an explicit visual pass/fail check, or deterministic bounding-box overlap checks).

### 4. Asymmetric Model Routing: Latency Skew vs. Prefix Caching

Splitting drafting (`gemini-3.5-flash-lite`) from multimodal reflection (`gemini-3.8-flash`) produced a stark resource skew:
- **V1 draft:** `4.7s`, `973` tokens (`0` thought tokens).
- **V2 reflection:** `117.8s` (including 1 transient HTTP 503 retry), `5,337` tokens (`2,012` prompt incl. image, `1,172` output, `2,153` thought).

That is a **~25× latency skew** and **~5.5× token skew** concentrated in the reflection stage, plus **0% cross-step KV prefix cache reuse** because the two steps hit different models with fresh prompts. Even with 0% cache reuse, however, stateless single-turn prompts kept total token volume ~10× below Lab 1's 12-turn transcript.

## Production Hardening Delta (Lab vs. Enterprise)

If this pattern moved from a learning lab into a production service, three pieces would need to change immediately:
1. **Replace regex tag glue with structured outputs / tool calls:** Parsing `<execute_python>` and a first-line JSON object via regex works with defensive fallbacks, but native JSON schema enforcement or tool calling eliminates format drift.
2. **Sandbox code execution out of process:** Running LLM-generated Python via in-process `exec()` is only acceptable locally. Multi-tenant production requires ephemeral isolation (container/microVM/WASM) with strict CPU/memory/time limits and zero host filesystem or network access.
3. **Close the reflection loop with a budget:** Add a lightweight visual check on V2 (or a bounded `max_reflections` cap) so newly introduced visual bugs like legend collisions trigger one targeted fix rather than shipping silently.
