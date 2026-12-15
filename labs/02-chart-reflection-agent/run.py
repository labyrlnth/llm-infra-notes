from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

from llm_gemini import GeminiClient, build_mock_clients
from workflow import run_workflow

DEFAULT_INSTRUCTION = (
    "Create a plot comparing Q1 coffee sales in 2024 and 2025 using the data in coffee_sales.csv."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lab 2: Multimodal chart-generation reflection workflow"
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Run with deterministic scripted mock models instead of live Gemini API.",
    )
    parser.add_argument(
        "--gen-model",
        default="gemini-3.8-flash",
        help="Gemini model ID for V1 draft chart generation (default: gemini-3.8-flash).",
    )
    parser.add_argument(
        "--reflect-model",
        default="gemini-3.8-flash",
        help="Gemini model ID for multimodal reflection and V2 refinement (default: gemini-3.8-flash).",
    )
    parser.add_argument(
        "--vertex-express",
        action="store_true",
        help="Use Vertex AI Express Mode endpoint (aiplatform.googleapis.com) with VERTEX_API_KEY.",
    )
    parser.add_argument(
        "--instruction",
        default=DEFAULT_INSTRUCTION,
        help="Natural-language chart request.",
    )
    parser.add_argument(
        "--dataset",
        default=None,
        help="Path to CSV dataset (default: fixture/coffee_sales.csv).",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    lab_root = Path(__file__).resolve().parent
    dataset_path = Path(args.dataset) if args.dataset else lab_root / "fixture" / "coffee_sales.csv"

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if args.mock:
        mode_label = "mock"
    elif args.gen_model == args.reflect_model:
        mode_label = args.gen_model.replace("/", "_")
    else:
        mode_label = f"{args.gen_model.replace('/', '_')}__to__{args.reflect_model.replace('/', '_')}"

    run_dir = lab_root / ".runs" / f"{timestamp}_{mode_label}"
    run_dir.mkdir(parents=True, exist_ok=True)

    if args.mock:
        gen_client, reflect_client = build_mock_clients(
            out_v1=run_dir / "chart_v1.png",
            out_v2=run_dir / "chart_v2.png",
        )
    else:
        try:
            gen_client = GeminiClient(
                model=args.gen_model,
                vertex_express=args.vertex_express,
            )
            reflect_client = GeminiClient(
                model=args.reflect_model,
                vertex_express=args.vertex_express,
            )
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    if not args.quiet:
        print(
            f"=== Lab 2 Run: gen={gen_client.model} reflect={reflect_client.model} "
            f"run_dir={run_dir} ==="
        )

    summary = run_workflow(
        dataset_path=dataset_path,
        user_instructions=args.instruction,
        gen_client=gen_client,
        reflect_client=reflect_client,
        run_dir=run_dir,
        verbose=not args.quiet,
    )

    print("\n=== Summary ===")
    print(f"status={summary.status}")
    print(f"total_latency_ms={summary.total_latency_ms}")
    print(
        f"tokens: prompt={summary.total_prompt_tokens} output={summary.total_output_tokens} "
        f"thought={summary.total_thought_tokens} total={summary.total_tokens}"
    )
    print(f"exec_attempts: v1={summary.v1_exec_attempts} v2={summary.v2_exec_attempts}")
    print(f"chart_v1={summary.chart_v1}")
    print(f"chart_v2={summary.chart_v2}")
    print(f"feedback={summary.feedback}")
    if summary.error:
        print(f"error={summary.error}")

    return 0 if summary.status == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
