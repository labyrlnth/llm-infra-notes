from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import time
from typing import Any

from llm_gemini import ModelClient
from tools import TOOL_DECLARATIONS, execute_tool, run_tests as run_tests_tool

SYSTEM_PROMPT = """You are a focused coding agent working inside a sandboxed Python workspace.
Your task is to diagnose and fix the failing unit tests using only the provided tools.

Rules:
- Start by inspecting files and running the tests to observe the actual failures.
- Read files before editing them so your `old_str` matches exact text and indentation.
- Make minimal, clean fixes inside the workspace. Do not edit tests unless a test itself is clearly broken (here the bugs are in the implementation).
- Always run `run_tests` after your edits to verify all tests pass before giving your final answer.
"""


@dataclass(frozen=True)
class Budget:
    max_steps: int = 12
    max_wall_time_s: float = 240.0
    max_total_tokens: int = 100_000
    max_identical_actions: int = 3


@dataclass
class TaskState:
    model: str
    status: str = "RUNNING"
    steps_taken: int = 0
    elapsed_s: float = 0.0
    prompt_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0
    total_tokens: int = 0
    files_read: list[str] = field(default_factory=list)
    files_edited: list[str] = field(default_factory=list)
    edit_count: int = 0
    last_test_passed: bool | None = None
    false_completion_rejections: int = 0
    loop_nudges: int = 0
    action_signatures: dict[str, int] = field(default_factory=dict)
    termination_reason: str = ""
    final_text: str = ""


def _action_signature(name: str, args: dict[str, Any], edit_count: int) -> str:
    payload: dict[str, Any] = {"name": name, "args": args}
    if name == "run_tests":
        payload["edit_count"] = edit_count
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"{name}:{digest}"


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_agent(
    client: ModelClient,
    workspace_dir: Path,
    run_dir: Path,
    task_prompt: str,
    budget: Budget | None = None,
    verbose: bool = True,
) -> TaskState:
    cfg = budget or Budget()
    run_dir.mkdir(parents=True, exist_ok=True)
    tool_outputs_dir = run_dir / "tool_outputs"
    tool_outputs_dir.mkdir(parents=True, exist_ok=True)

    transcript_path = run_dir / "transcript.json"
    state_path = run_dir / "task_state.json"
    trace_path = run_dir / "trace.jsonl"

    transcript: list[dict[str, Any]] = [
        {"role": "user", "parts": [{"text": task_prompt}]}
    ]
    state = TaskState(model=client.model)
    started_at = time.monotonic()

    def persist() -> None:
        state.elapsed_s = round(time.monotonic() - started_at, 3)
        _write_json(transcript_path, transcript)
        _write_json(state_path, asdict(state))

    persist()

    while True:
        elapsed = time.monotonic() - started_at
        if elapsed >= cfg.max_wall_time_s:
            state.status = "BUDGET_EXCEEDED_TIME"
            state.termination_reason = (
                f"Reached wall-time budget ({elapsed:.2f}s >= {cfg.max_wall_time_s:.2f}s)."
            )
            persist()
            break

        if state.steps_taken >= cfg.max_steps:
            state.status = "BUDGET_EXCEEDED_STEPS"
            state.termination_reason = (
                f"Reached step budget ({state.steps_taken} >= {cfg.max_steps})."
            )
            persist()
            break

        if state.total_tokens >= cfg.max_total_tokens:
            state.status = "BUDGET_EXCEEDED_TOKENS"
            state.termination_reason = (
                f"Reached token budget ({state.total_tokens} >= {cfg.max_total_tokens})."
            )
            persist()
            break

        response = client.generate(SYSTEM_PROMPT, transcript, TOOL_DECLARATIONS)
        state.steps_taken += 1
        state.prompt_tokens += response.usage.get("prompt_tokens", 0)
        state.cached_tokens += response.usage.get("cached_tokens", 0)
        state.output_tokens += response.usage.get("output_tokens", 0)
        state.thought_tokens += response.usage.get("thought_tokens", 0)
        state.total_tokens += response.usage.get("total_tokens", 0)

        transcript.append(response.raw_content)

        step_trace: dict[str, Any] = {
            "step": state.steps_taken,
            "latency_ms": response.latency_ms,
            "usage": response.usage,
            "tool_calls": [],
            "events": [],
        }

        if response.tool_calls:
            response_parts: list[dict[str, Any]] = []
            aborted_for_loop = False

            for idx, call in enumerate(response.tool_calls, start=1):
                name = call["name"]
                args = call.get("args") or {}
                sig = _action_signature(name, args, state.edit_count)
                count = state.action_signatures.get(sig, 0) + 1
                state.action_signatures[sig] = count

                if count >= cfg.max_identical_actions:
                    state.status = "LOOP_DETECTED"
                    state.termination_reason = (
                        f"Aborted on step {state.steps_taken}: action {sig} repeated {count} times."
                    )
                    step_trace["events"].append(
                        {"type": "loop_detected", "signature": sig, "count": count}
                    )
                    if verbose:
                        print(
                            f"[step {state.steps_taken}] LOOP_DETECTED on {name} ({sig}, count={count})"
                        )
                    aborted_for_loop = True
                    break

                payload, raw_output = execute_tool(workspace_dir, name, args)
                raw_file = tool_outputs_dir / f"step_{state.steps_taken:02d}_{idx:02d}_{name}.txt"
                raw_file.write_text(raw_output, encoding="utf-8")

                if name == "read_file" and payload.get("ok"):
                    rel = payload["path"]
                    if rel not in state.files_read:
                        state.files_read.append(rel)
                elif name == "edit_file" and payload.get("ok"):
                    rel = payload["path"]
                    if rel not in state.files_edited:
                        state.files_edited.append(rel)
                    state.edit_count += 1
                elif name == "run_tests" and payload.get("ok"):
                    state.last_test_passed = bool(payload.get("passed"))

                if count == cfg.max_identical_actions - 1:
                    state.loop_nudges += 1
                    payload = dict(payload)
                    payload["loop_warning"] = (
                        f"LOOP_WARNING: {name} with identical arguments was called {count} times. "
                        "Inspect files or change strategy instead of repeating the same call."
                    )
                    step_trace["events"].append(
                        {"type": "loop_nudge", "signature": sig, "count": count}
                    )

                step_trace["tool_calls"].append(
                    {
                        "name": name,
                        "args": args,
                        "ok": payload.get("ok", False),
                        "passed": payload.get("passed"),
                        "raw_log": raw_file.relative_to(run_dir).as_posix(),
                    }
                )

                if verbose:
                    status_tag = "ok" if payload.get("ok") else f"err:{payload.get('error')}"
                    if name == "run_tests" and payload.get("ok"):
                        status_tag = "PASS" if payload.get("passed") else "FAIL"
                    print(
                        f"[step {state.steps_taken}] tool={name} args={json.dumps(args)} -> {status_tag}"
                    )

                fr: dict[str, Any] = {"name": name, "response": payload}
                if "id" in call:
                    fr["id"] = call["id"]
                response_parts.append({"functionResponse": fr})

            if aborted_for_loop:
                _append_jsonl(trace_path, step_trace)
                persist()
                break

            transcript.append({"role": "user", "parts": response_parts})
            _append_jsonl(trace_path, step_trace)
            persist()
            continue

        # Model returned no tool calls: run independent verification before accepting completion.
        verify_payload, verify_raw = run_tests_tool(workspace_dir)
        verify_file = tool_outputs_dir / f"step_{state.steps_taken:02d}_verify_run_tests.txt"
        verify_file.write_text(verify_raw, encoding="utf-8")
        passed = bool(verify_payload.get("passed"))
        state.last_test_passed = passed

        if passed:
            state.status = "SUCCESS"
            state.final_text = response.text
            state.termination_reason = "Independent test verification passed."
            step_trace["events"].append({"type": "verification_passed"})
            if verbose:
                print(
                    f"[step {state.steps_taken}] model claimed done -> independent verifier: PASS"
                )
            _append_jsonl(trace_path, step_trace)
            persist()
            break

        state.false_completion_rejections += 1
        step_trace["events"].append(
            {
                "type": "verification_rejected",
                "exit_code": verify_payload.get("exit_code"),
                "raw_log": verify_file.relative_to(run_dir).as_posix(),
            }
        )
        if verbose:
            print(
                f"[step {state.steps_taken}] model claimed done -> independent verifier: FAIL (rejected)"
            )

        feedback = (
            "VERIFICATION_FAILED: You stopped before the test suite passed. "
            f"Independent `run_tests` failed with exit code {verify_payload.get('exit_code')}:\n\n"
            f"{verify_payload.get('output', '')}\n\n"
            "Inspect the failing tests and continue fixing the implementation."
        )
        transcript.append({"role": "user", "parts": [{"text": feedback}]})
        _append_jsonl(trace_path, step_trace)
        persist()

    return state
