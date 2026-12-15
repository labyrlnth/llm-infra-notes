from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
import time
import traceback
from typing import Any

import matplotlib

matplotlib.use("Agg")  # Headless rendering for CLI/server environments

import pandas as pd

from llm_gemini import LLMResponse, MultimodalClient


EXECUTE_PYTHON_RE = re.compile(r"<execute_python>([\s\S]*?)</execute_python>")


@dataclass
class ExecutionResult:
    ok: bool
    attempts: int
    final_code: str
    error: str | None = None
    fix_usage: dict[str, int] = field(default_factory=dict)


@dataclass
class WorkflowSummary:
    status: str
    instruction: str
    dataset_path: str
    generation_model: str
    reflection_model: str
    chart_v1: str
    chart_v2: str
    code_v1: str
    code_v2: str
    feedback: str
    total_latency_ms: int
    total_prompt_tokens: int
    total_output_tokens: int
    total_thought_tokens: int
    total_tokens: int
    v1_exec_attempts: int
    v2_exec_attempts: int
    error: str | None = None


def load_and_prepare_data(csv_path: Path | str) -> pd.DataFrame:
    """Load coffee_sales.csv and derive integer quarter/month/year columns."""
    df = pd.read_csv(csv_path)
    df["date"] = pd.to_datetime(df["date"])
    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month.astype(int)
    df["quarter"] = df["date"].dt.quarter.astype(int)
    return df


def extract_python_code(text: str) -> str:
    """Extract Python code wrapped in <execute_python>...</execute_python> tags."""
    match = EXECUTE_PYTHON_RE.search(text)
    if match:
        return match.group(1).strip()
    # Fallback: strip markdown fences if the model ignored the tag instruction
    fence = re.search(r"```(?:python)?\s*([\s\S]*?)```", text)
    if fence:
        return fence.group(1).strip()
    return ""


def parse_reflection_output(content: str) -> tuple[str, str]:
    """Parse first-line JSON feedback and <execute_python> code from reflection output."""
    lines = [line for line in content.strip().splitlines() if line.strip()]
    json_line = lines[0].strip() if lines else ""

    obj: dict[str, Any] = {}
    try:
        obj = json.loads(json_line)
    except Exception:
        m_json = re.search(r"\{.*?\}", content, flags=re.DOTALL)
        if m_json:
            try:
                obj = json.loads(m_json.group(0))
            except Exception as exc:
                obj = {"feedback": f"Failed to parse JSON feedback: {exc}"}
        else:
            obj = {"feedback": "No JSON feedback object found in reflection output."}

    feedback = str(obj.get("feedback", "")).strip()
    refined_code = extract_python_code(content)
    return feedback, refined_code


def _build_generation_prompt(instruction: str, out_path_v1: Path | str) -> str:
    return f"""You are a data visualization expert.

Return your answer *strictly* in this format:

<execute_python>
# valid python code here
</execute_python>

Do not add explanations, only the tags and the code.

The code should create a visualization from a DataFrame 'df' with these columns:
- date   (datetime64 — already parsed; use df['date'].dt.year, df['date'].dt.month, etc.)
- time   (string, HH:MM — do NOT concatenate or combine with the date column)
- cash_type (string: 'card' or 'cash')
- card (string)
- price (float)
- coffee_name (string)
- quarter (int, 1-4 — already computed, use directly)
- month  (int, 1-12 — already computed, use directly)
- year   (int, e.g. 2024 — already computed, use directly)

User instruction: {instruction}

Requirements for the code:
1. Assume the DataFrame is already loaded as 'df'.
2. Use matplotlib for plotting (no seaborn).
3. Add clear title, axis labels, and legend if needed.
4. Save the figure as '{out_path_v1}' with dpi=300.
5. Do not call plt.show().
6. Close all plots with plt.close().
7. Add all necessary Python import statements.
8. CRITICAL: 'date' is datetime64 — never use string concatenation on it.
   Filter by year/quarter using the 'year' and 'quarter' integer columns.
9. Do NOT use ax.bar_label / plt.bar_label. If you want value labels, use ax.text with f-strings.
10. Only use plain format strings such as f"{{v:,.0f}}" (no spaces inside the format specifier).
11. Stick to basic, widely supported matplotlib functions.

Return ONLY the code wrapped in <execute_python> tags.
"""


def _build_reflection_prompt(
    instruction: str,
    code_v1: str,
    out_path_v2: Path | str,
) -> str:
    return f"""You are a data visualization expert.
Your task: critique the attached chart and the original code against the given instruction,
then return improved matplotlib code.

Original code (for context):
<execute_python>
{code_v1}
</execute_python>

OUTPUT FORMAT (STRICT):
1) First line: a valid JSON object with ONLY the "feedback" field.
Example: {{"feedback": "The legend is unclear and the axis labels overlap."}}

2) After a newline, output ONLY the refined Python code wrapped in:
<execute_python>
...
</execute_python>

3) Import all necessary libraries in the code. Don't assume any imports from the original code.

HARD CONSTRAINTS:
- Do NOT include Markdown, backticks, or any extra prose outside the two parts above.
- Use pandas/matplotlib/numpy only (no seaborn).
- Assume df already exists; do not read from files.
- Save to '{out_path_v2}' with dpi=300.
- Always call plt.close() at the end (no plt.show()).
- Include all necessary import statements.
- Do NOT use ax.bar_label / plt.bar_label. If you want value labels, use ax.text with f-strings.
- Only use plain format strings such as f"{{v:,.0f}}" (no spaces inside the format specifier).
- Stick to basic, widely supported matplotlib functions.

IMPORTANT: The 'date' column is already a pandas datetime64 type.
- NEVER do: df['date'] + ' ' + df['time']
- ALWAYS filter by year/quarter using the integer columns: df[df['year'] == 2024]

Schema (columns available in df):
- date (datetime64), time (string), cash_type (string), card (string),
  price (float), coffee_name (string), quarter (int), month (int), year (int)

Instruction:
{instruction}
"""


def _build_fix_prompt(code: str, error_tb: str, out_path: Path | str) -> str:
    return f"""The following Python matplotlib code failed to execute against DataFrame `df`.
Fix the bug and return ONLY the corrected Python code wrapped in <execute_python>...</execute_python> tags.
Save the figure to '{out_path}' with dpi=300, call plt.close(), and do not call plt.show().

Broken code:
<execute_python>
{code}
</execute_python>

Traceback:
{error_tb}
"""


def generate_chart_code(
    client: MultimodalClient,
    instruction: str,
    out_path_v1: Path | str,
) -> tuple[LLMResponse, str]:
    prompt = _build_generation_prompt(instruction, out_path_v1)
    resp = client.generate(prompt=prompt)
    code = extract_python_code(resp.text)
    return resp, code


def reflect_on_image_and_regenerate(
    client: MultimodalClient,
    chart_path: Path | str,
    instruction: str,
    out_path_v2: Path | str,
    code_v1: str,
) -> tuple[LLMResponse, str, str]:
    prompt = _build_reflection_prompt(instruction, code_v1, out_path_v2)
    resp = client.generate(prompt=prompt, image_path=chart_path)
    feedback, refined_code = parse_reflection_output(resp.text)
    return resp, feedback, refined_code


def execute_chart_code(
    code: str,
    df: pd.DataFrame,
    out_path: Path | str,
    fix_client: MultimodalClient | None = None,
    max_fix_retries: int = 1,
) -> ExecutionResult:
    """Execute generated plotting code with `df` in scope; retry once via LLM fix on failure."""
    out_file = Path(out_path)
    current_code = code
    fix_usage: dict[str, int] = {
        "prompt_tokens": 0,
        "output_tokens": 0,
        "thought_tokens": 0,
        "total_tokens": 0,
    }

    for attempt in range(1, max_fix_retries + 2):
        if not current_code.strip():
            return ExecutionResult(
                ok=False,
                attempts=attempt,
                final_code=current_code,
                error="No executable Python code found in <execute_python> tags.",
                fix_usage=fix_usage,
            )

        exec_globals: dict[str, Any] = {"df": df.copy()}
        try:
            exec(compile(current_code, "<generated_chart>", "exec"), exec_globals)
            if not out_file.exists() or out_file.stat().st_size == 0:
                raise RuntimeError(f"Code ran without error but did not create {out_file}")
            return ExecutionResult(
                ok=True,
                attempts=attempt,
                final_code=current_code,
                fix_usage=fix_usage,
            )
        except Exception:
            tb = traceback.format_exc()
            if fix_client is None or attempt > max_fix_retries:
                return ExecutionResult(
                    ok=False,
                    attempts=attempt,
                    final_code=current_code,
                    error=tb,
                    fix_usage=fix_usage,
                )
            fix_resp = fix_client.generate(_build_fix_prompt(current_code, tb, out_file))
            for k in fix_usage:
                fix_usage[k] += fix_resp.usage.get(k, 0)
            fixed = extract_python_code(fix_resp.text)
            if fixed:
                current_code = fixed

    return ExecutionResult(
        ok=False,
        attempts=max_fix_retries + 1,
        final_code=current_code,
        error="Unexpected execution fallthrough.",
        fix_usage=fix_usage,
    )


def _append_trace(trace_path: Path, event: dict[str, Any]) -> None:
    with trace_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event) + "\n")


def run_workflow(
    dataset_path: Path | str,
    user_instructions: str,
    gen_client: MultimodalClient,
    reflect_client: MultimodalClient,
    run_dir: Path,
    verbose: bool = True,
) -> WorkflowSummary:
    """End-to-end 4-step chart reflection workflow with persisted artifacts and trace."""
    run_dir.mkdir(parents=True, exist_ok=True)
    trace_path = run_dir / "trace.jsonl"
    out_v1 = run_dir / "chart_v1.png"
    out_v2 = run_dir / "chart_v2.png"
    code_v1_path = run_dir / "code_v1.py"
    code_v2_path = run_dir / "code_v2.py"
    feedback_path = run_dir / "feedback.txt"
    summary_path = run_dir / "summary.json"

    t_start = time.monotonic()
    totals = {"prompt_tokens": 0, "output_tokens": 0, "thought_tokens": 0, "total_tokens": 0}

    def add_usage(usage: dict[str, int]) -> None:
        for k in totals:
            totals[k] += usage.get(k, 0)

    def log(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    # Step 0: Load dataset
    df = load_and_prepare_data(dataset_path)
    log(f"[Step 0] Loaded {len(df)} rows from {dataset_path} (years={sorted(df['year'].unique().tolist())})")
    _append_trace(
        trace_path,
        {"step": "load_data", "rows": len(df), "columns": list(df.columns)},
    )

    # Step 1: Generate V1 code
    log(f"[Step 1] Generating draft chart code (V1) with {gen_client.model}...")
    resp_v1, code_v1 = generate_chart_code(gen_client, user_instructions, out_v1)
    add_usage(resp_v1.usage)
    code_v1_path.write_text(code_v1 + "\n", encoding="utf-8")
    _append_trace(
        trace_path,
        {
            "step": "generate_v1",
            "model": gen_client.model,
            "latency_ms": resp_v1.latency_ms,
            "usage": resp_v1.usage,
            "code_chars": len(code_v1),
        },
    )
    log(
        f"         Done in {resp_v1.latency_ms}ms "
        f"(prompt={resp_v1.usage['prompt_tokens']}, out={resp_v1.usage['output_tokens']}, "
        f"thought={resp_v1.usage['thought_tokens']})"
    )

    # Step 2: Execute V1
    log(f"[Step 2] Executing V1 code -> {out_v1.name}...")
    exec_v1 = execute_chart_code(code_v1, df, out_v1, fix_client=gen_client, max_fix_retries=1)
    add_usage(exec_v1.fix_usage)
    if exec_v1.final_code != code_v1:
        code_v1 = exec_v1.final_code
        code_v1_path.write_text(code_v1 + "\n", encoding="utf-8")
    _append_trace(
        trace_path,
        {
            "step": "execute_v1",
            "ok": exec_v1.ok,
            "attempts": exec_v1.attempts,
            "fix_usage": exec_v1.fix_usage,
            "error": exec_v1.error,
        },
    )
    if not exec_v1.ok:
        summary = WorkflowSummary(
            status="FAILED_V1_EXEC",
            instruction=user_instructions,
            dataset_path=str(dataset_path),
            generation_model=gen_client.model,
            reflection_model=reflect_client.model,
            chart_v1=str(out_v1),
            chart_v2=str(out_v2),
            code_v1=str(code_v1_path),
            code_v2=str(code_v2_path),
            feedback="",
            total_latency_ms=int((time.monotonic() - t_start) * 1000),
            total_prompt_tokens=totals["prompt_tokens"],
            total_output_tokens=totals["output_tokens"],
            total_thought_tokens=totals["thought_tokens"],
            total_tokens=totals["total_tokens"],
            v1_exec_attempts=exec_v1.attempts,
            v2_exec_attempts=0,
            error=exec_v1.error,
        )
        summary_path.write_text(json.dumps(asdict(summary), indent=2) + "\n", encoding="utf-8")
        return summary
    log(f"         Rendered {out_v1.name} ({out_v1.stat().st_size:,} bytes, attempts={exec_v1.attempts})")

    # Step 3: Reflect on V1 image + code -> feedback + V2 code
    log(f"[Step 3] Reflecting on {out_v1.name} + V1 code with {reflect_client.model}...")
    resp_v2, feedback, code_v2 = reflect_on_image_and_regenerate(
        client=reflect_client,
        chart_path=out_v1,
        instruction=user_instructions,
        out_path_v2=out_v2,
        code_v1=code_v1,
    )
    add_usage(resp_v2.usage)
    feedback_path.write_text(feedback + "\n", encoding="utf-8")
    code_v2_path.write_text(code_v2 + "\n", encoding="utf-8")
    _append_trace(
        trace_path,
        {
            "step": "reflect_v2",
            "model": reflect_client.model,
            "latency_ms": resp_v2.latency_ms,
            "usage": resp_v2.usage,
            "feedback": feedback,
            "code_chars": len(code_v2),
        },
    )
    log(
        f"         Done in {resp_v2.latency_ms}ms "
        f"(prompt={resp_v2.usage['prompt_tokens']}, out={resp_v2.usage['output_tokens']}, "
        f"thought={resp_v2.usage['thought_tokens']})"
    )
    log(f"         Feedback: {feedback}")

    # Step 4: Execute V2
    log(f"[Step 4] Executing V2 code -> {out_v2.name}...")
    exec_v2 = execute_chart_code(code_v2, df, out_v2, fix_client=reflect_client, max_fix_retries=1)
    add_usage(exec_v2.fix_usage)
    if exec_v2.final_code != code_v2:
        code_v2 = exec_v2.final_code
        code_v2_path.write_text(code_v2 + "\n", encoding="utf-8")
    _append_trace(
        trace_path,
        {
            "step": "execute_v2",
            "ok": exec_v2.ok,
            "attempts": exec_v2.attempts,
            "fix_usage": exec_v2.fix_usage,
            "error": exec_v2.error,
        },
    )

    status = "SUCCESS" if exec_v2.ok else "FAILED_V2_EXEC"
    if exec_v2.ok:
        log(f"         Rendered {out_v2.name} ({out_v2.stat().st_size:,} bytes, attempts={exec_v2.attempts})")

    summary = WorkflowSummary(
        status=status,
        instruction=user_instructions,
        dataset_path=str(dataset_path),
        generation_model=gen_client.model,
        reflection_model=reflect_client.model,
        chart_v1=str(out_v1),
        chart_v2=str(out_v2),
        code_v1=str(code_v1_path),
        code_v2=str(code_v2_path),
        feedback=feedback,
        total_latency_ms=int((time.monotonic() - t_start) * 1000),
        total_prompt_tokens=totals["prompt_tokens"],
        total_output_tokens=totals["output_tokens"],
        total_thought_tokens=totals["thought_tokens"],
        total_tokens=totals["total_tokens"],
        v1_exec_attempts=exec_v1.attempts,
        v2_exec_attempts=exec_v2.attempts,
        error=exec_v2.error,
    )
    summary_path.write_text(json.dumps(asdict(summary), indent=2) + "\n", encoding="utf-8")
    return summary
