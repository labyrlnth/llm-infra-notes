# Lab 2: Multimodal Chart-Reflection Agent

Extracted from DeepLearning.AI's *Agentic AI* Module 2 lab (`M2_UGL_1.ipynb`) and adapted to this repo's framework-free Gemini REST client + trace-logging pattern.

## What This Lab Tests

A 4-step **multimodal reflection workflow** (`workflow.py`) that generates a data visualization, renders it, visually critiques the rendered PNG alongside the source code, and regenerates an improved chart:

1. **Generate V1 code (`generate_chart_code`)**: Prompts a generation model with the `coffee_sales.csv` schema and strict `matplotlib` constraints, returning code wrapped in `<execute_python>...</execute_python>` tags.
2. **Execute V1 (`execute_chart_code`)**: Extracts and runs the code against `df` to render `chart_v1.png`, with an automatic 1-retry LLM error-fix fallback if execution fails.
3. **Multimodal reflection (`reflect_on_image_and_regenerate`)**: Base64-encodes `chart_v1.png` and passes **both the image and `code_v1`** to a multimodal reflection model, which outputs a single-line JSON `{"feedback": "..."}` critique plus refined `<execute_python>` code.
4. **Execute V2**: Extracts and runs the refined code to produce `chart_v2.png`.

Every run persists isolated artifacts under `.runs/<timestamp>_<mode>/`:
- `code_v1.py`, `chart_v1.png`
- `feedback.txt`
- `code_v2.py`, `chart_v2.png`
- `trace.jsonl` (per-step latency, token/thought breakdown, execution attempts)
- `summary.json`

## Dataset Fixture (`fixture/coffee_sales.csv`)

A deterministic synthetic coffee vending-machine transaction log matching the notebook schema (`date`, `time`, `cash_type`, `card`, `price`, `coffee_name`), spanning 2024–2025 across 8 drink types so Q1 2024 vs. Q1 2025 comparisons show clear drink-level shifts.

## Captured Live Run (`sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/`)

A live run pairing `gemini-3.5-flash-lite` (V1 draft) with `gemini-3.8-flash` (V2 multimodal reflection) is checked in for inspection (see the full engineering write-up in [Lab 2 Note](../../notes/2026-12-15-lab-2-multimodal-chart-reflection.md)):
- [`chart_v1.png`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v1.png) & [`code_v1.py`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/code_v1.py): V1 draft chart and generated matplotlib code (4.7s, 973 tokens).
- [`feedback.txt`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/feedback.txt): multimodal critique returned by `gemini-3.8-flash`.
- [`chart_v2.png`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v2.png) & [`code_v2.py`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/code_v2.py): V2 refined chart and code (117.8s incl. 1 transient 503 retry, 5,337 tokens incl. 2,153 thought tokens).
- [`trace.jsonl`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/trace.jsonl) & [`summary.json`](sample_runs/gemini-3.5-flash-lite__to__gemini-3.8-flash/summary.json): per-step latency, token breakdown, and execution attempts.

## Commands

Run unit tests (`$0`, deterministic):
```bash
python3 -m unittest test_workflow.py -v
```

Run scripted mock workflow (`$0`):
```bash
python3 run.py --mock
```

Run live against Gemini (Google AI Studio):
```bash
export GEMINI_API_KEY="..."
python3 run.py --gen-model gemini-3.8-flash --reflect-model gemini-3.8-flash
```

Run live against Gemini (Vertex AI Express Mode):
```bash
export VERTEX_API_KEY="..."
python3 run.py --vertex-express --gen-model gemini-3.8-flash --reflect-model gemini-3.8-flash
```
