from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from llm_gemini import MockMultimodalClient, build_mock_clients
from workflow import (
    execute_chart_code,
    extract_python_code,
    load_and_prepare_data,
    parse_reflection_output,
    run_workflow,
)

FIXTURE_CSV = Path(__file__).resolve().parent / "fixture" / "coffee_sales.csv"


class TestChartReflectionWorkflow(unittest.TestCase):
    def test_load_and_prepare_data(self) -> None:
        df = load_and_prepare_data(FIXTURE_CSV)
        self.assertGreater(len(df), 100)
        for col in ("date", "time", "cash_type", "card", "price", "coffee_name", "year", "month", "quarter"):
            self.assertIn(col, df.columns)
        self.assertTrue(str(df["date"].dtype).startswith("datetime64"))
        self.assertIn(2024, set(df["year"].unique()))
        self.assertIn(2025, set(df["year"].unique()))

    def test_extract_python_code_tags_and_fence_fallback(self) -> None:
        tagged = "ignored\n<execute_python>\nprint('ok')\n</execute_python>\ntrailing"
        self.assertEqual(extract_python_code(tagged), "print('ok')")

        fenced = "```python\nx = 1\n```"
        self.assertEqual(extract_python_code(fenced), "x = 1")

    def test_parse_reflection_output(self) -> None:
        raw = (
            '{"feedback": "Axis labels overlap."}\n'
            "<execute_python>\nimport matplotlib.pyplot as plt\n</execute_python>"
        )
        feedback, code = parse_reflection_output(raw)
        self.assertEqual(feedback, "Axis labels overlap.")
        self.assertIn("matplotlib.pyplot", code)

    def test_execute_chart_code_retries_and_recovers(self) -> None:
        df = load_and_prepare_data(FIXTURE_CSV)
        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "fixed.png"
            broken_code = "import matplotlib.pyplot as plt\nraise ValueError('boom')"
            fixed_reply = f"""<execute_python>
import matplotlib.pyplot as plt
fig, ax = plt.subplots()
ax.bar(['A', 'B'], [1, 2])
plt.savefig({str(out_png)!r}, dpi=100)
plt.close()
</execute_python>"""
            fixer = MockMultimodalClient([fixed_reply], model="mock:fixer")
            res = execute_chart_code(broken_code, df, out_png, fix_client=fixer, max_fix_retries=1)
            self.assertTrue(res.ok)
            self.assertEqual(res.attempts, 2)
            self.assertTrue(out_png.exists())
            self.assertGreater(out_png.stat().st_size, 0)
            self.assertEqual(len(fixer.calls), 1)

    def test_end_to_end_mock_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            gen_client, reflect_client = build_mock_clients(
                out_v1=run_dir / "chart_v1.png",
                out_v2=run_dir / "chart_v2.png",
            )
            summary = run_workflow(
                dataset_path=FIXTURE_CSV,
                user_instructions="Compare Q1 coffee sales in 2024 and 2025.",
                gen_client=gen_client,
                reflect_client=reflect_client,
                run_dir=run_dir,
                verbose=False,
            )
            self.assertEqual(summary.status, "SUCCESS")
            self.assertTrue((run_dir / "chart_v1.png").exists())
            self.assertTrue((run_dir / "chart_v2.png").exists())
            self.assertTrue((run_dir / "code_v1.py").exists())
            self.assertTrue((run_dir / "code_v2.py").exists())
            self.assertTrue((run_dir / "feedback.txt").exists())
            self.assertTrue((run_dir / "summary.json").exists())

            # Verify multimodal reflection actually received chart_v1.png
            self.assertEqual(len(reflect_client.calls), 1)
            self.assertEqual(reflect_client.calls[0]["image_path"], str(run_dir / "chart_v1.png"))

            # Verify trace.jsonl has all 5 lifecycle events
            events = [
                json.loads(line)
                for line in (run_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(
                [e["step"] for e in events],
                ["load_data", "generate_v1", "execute_v1", "reflect_v2", "execute_v2"],
            )


if __name__ == "__main__":
    unittest.main()
