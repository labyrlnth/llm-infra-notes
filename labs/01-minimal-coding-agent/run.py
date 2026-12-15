from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sys

from llm_gemini import GeminiClient, build_mock_model
from loop import Budget, run_agent

DEFAULT_TASK = (
    "Fix the failing unit tests in this Python workspace. "
    "Inspect the codebase, run tests, make minimal clean edits, and verify that all tests pass."
)


def _ignore_pycache(_dir: str, entries: list[str]) -> set[str]:
    return {e for e in entries if e == "__pycache__" or e.endswith(".pyc")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lab 1: Minimal coding-agent ReAct loop")
    parser.add_argument(
        "--mock",
        choices=["happy_path", "false_done", "loop_detect", "sandbox_escape"],
        help="Run with a deterministic scripted mock model instead of the live Gemini API.",
    )
    parser.add_argument(
        "--model",
        default="gemini-3.8-flash",
        help="Gemini model ID to use for live runs (default: gemini-3.8-flash).",
    )
    parser.add_argument(
        "--vertex-express",
        action="store_true",
        help="Use Vertex AI Express Mode endpoint (aiplatform.googleapis.com) with VERTEX_API_KEY.",
    )
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--max-time", type=float, default=240.0)
    parser.add_argument("--max-tokens", type=int, default=100_000)
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Operate directly on fixture/ instead of copying into .runs/ (not recommended).",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    lab_root = Path(__file__).resolve().parent
    fixture_dir = lab_root / "fixture"

    mode_label = f"mock_{args.mock}" if args.mock else args.model.replace("/", "_")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = lab_root / ".runs" / f"{timestamp}_{mode_label}"
    run_dir.mkdir(parents=True, exist_ok=True)

    if args.in_place:
        workspace_dir = fixture_dir
    else:
        workspace_dir = run_dir / "workspace"
        shutil.copytree(fixture_dir, workspace_dir, ignore=_ignore_pycache)

    if args.mock:
        client = build_mock_model(args.mock)
    else:
        try:
            client = GeminiClient(model=args.model, vertex_express=args.vertex_express)
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    budget = Budget(
        max_steps=args.max_steps,
        max_wall_time_s=args.max_time,
        max_total_tokens=args.max_tokens,
    )

    if not args.quiet:
        print(f"=== Lab 1 Run: model={client.model} workspace={workspace_dir} ===")

    state = run_agent(
        client=client,
        workspace_dir=workspace_dir,
        run_dir=run_dir,
        task_prompt=DEFAULT_TASK,
        budget=budget,
        verbose=not args.quiet,
    )

    print("\n=== Summary ===")
    print(f"status={state.status}")
    print(f"reason={state.termination_reason}")
    print(f"steps={state.steps_taken} elapsed_s={state.elapsed_s}")
    print(
        f"tokens: prompt={state.prompt_tokens} cached={state.cached_tokens} "
        f"output={state.output_tokens} thought={state.thought_tokens} total={state.total_tokens}"
    )
    print(
        f"files_read={state.files_read} files_edited={state.files_edited} "
        f"false_completion_rejections={state.false_completion_rejections} "
        f"loop_nudges={state.loop_nudges}"
    )
    print(f"run_dir={run_dir}")
    if state.final_text:
        print(f"final_response={state.final_text}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
