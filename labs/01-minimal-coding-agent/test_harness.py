from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock
import urllib.error

from llm_gemini import GeminiClient, MockModel, build_mock_model
from loop import Budget, run_agent
from tools import execute_tool, run_tests

LAB_ROOT = Path(__file__).resolve().parent
FIXTURE_DIR = LAB_ROOT / "fixture"


def _copy_fixture(dest: Path) -> Path:
    ws = dest / "workspace"
    shutil.copytree(
        FIXTURE_DIR,
        ws,
        ignore=lambda _d, entries: {e for e in entries if e == "__pycache__" or e.endswith(".pyc")},
    )
    return ws


class AgentHarnessTests(unittest.TestCase):
    def test_baseline_fixture_has_3_failures(self) -> None:
        payload, raw = run_tests(FIXTURE_DIR)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["passed"])
        self.assertNotEqual(payload["exit_code"], 0)
        self.assertIn("Ran 6 tests", raw)
        self.assertIn("failures=3", raw)

    def test_happy_path_reaches_success_and_separates_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            run_dir = tmp_path / "run"

            state = run_agent(
                client=build_mock_model("happy_path"),
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Fix the failing unit tests.",
                verbose=False,
            )

            self.assertEqual(state.status, "SUCCESS")
            self.assertEqual(state.false_completion_rejections, 0)
            self.assertEqual(sorted(state.files_edited), ["limiter/bucket.py", "limiter/config.py"])
            self.assertTrue(state.last_test_passed)

            # Separated artifacts exist on disk
            self.assertTrue((run_dir / "transcript.json").is_file())
            self.assertTrue((run_dir / "task_state.json").is_file())
            self.assertTrue((run_dir / "trace.jsonl").is_file())
            tool_logs = list((run_dir / "tool_outputs").glob("*.txt"))
            self.assertGreaterEqual(len(tool_logs), 5)

            # Original fixture remains untouched
            fixture_payload, _ = run_tests(FIXTURE_DIR)
            self.assertFalse(fixture_payload["passed"])

    def test_false_done_rejected_then_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            run_dir = tmp_path / "run"

            state = run_agent(
                client=build_mock_model("false_done"),
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Fix the failing unit tests.",
                verbose=False,
            )

            self.assertEqual(state.status, "SUCCESS")
            self.assertEqual(state.false_completion_rejections, 1)
            self.assertTrue(state.last_test_passed)

            transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
            joined = json.dumps(transcript)
            self.assertIn("VERIFICATION_FAILED", joined)

    def test_loop_detection_nudges_and_aborts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            run_dir = tmp_path / "run"

            state = run_agent(
                client=build_mock_model("loop_detect"),
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Fix the failing unit tests.",
                budget=Budget(max_steps=10, max_identical_actions=3),
                verbose=False,
            )

            self.assertEqual(state.status, "LOOP_DETECTED")
            self.assertGreaterEqual(state.loop_nudges, 1)
            self.assertEqual(state.steps_taken, 3)

    def test_step_budget_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            run_dir = tmp_path / "run"

            state = run_agent(
                client=build_mock_model("happy_path"),
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Fix the failing unit tests.",
                budget=Budget(max_steps=2),
                verbose=False,
            )

            self.assertEqual(state.status, "BUDGET_EXCEEDED_STEPS")
            self.assertEqual(state.steps_taken, 2)

    def test_sandbox_escape_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            outside_secret = tmp_path / "secret.txt"
            outside_secret.write_text("do-not-read", encoding="utf-8")

            p1, _ = execute_tool(ws, "read_file", {"path": "../secret.txt"})
            self.assertFalse(p1["ok"])
            self.assertIn("escapes", p1["error"])

            p2, _ = execute_tool(
                ws,
                "edit_file",
                {"path": "/etc/passwd", "old_str": "root", "new_str": "evil"},
            )
            self.assertFalse(p2["ok"])
            self.assertIn("Absolute paths", p2["error"])

            run_dir = tmp_path / "run"
            state = run_agent(
                client=build_mock_model("sandbox_escape"),
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Fix the failing unit tests.",
                budget=Budget(max_steps=3),
                verbose=False,
            )
            self.assertEqual(state.status, "BUDGET_EXCEEDED_STEPS")
            self.assertEqual(state.files_edited, [])

    def test_thought_signature_preserved_verbatim_across_turns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = _copy_fixture(tmp_path)
            run_dir = tmp_path / "run"

            client = MockModel(
                scripted_turns=[
                    {
                        "role": "model",
                        "parts": [
                            {
                                "thoughtSignature": "sig-abc-123",
                                "functionCall": {"name": "list_files", "args": {}},
                            }
                        ],
                    },
                    {
                        "role": "model",
                        "parts": [{"text": "Done checking."}],
                    },
                ]
            )

            run_agent(
                client=client,
                workspace_dir=ws,
                run_dir=run_dir,
                task_prompt="Inspect workspace.",
                budget=Budget(max_steps=2),
                verbose=False,
            )

            self.assertGreaterEqual(len(client.requests_seen), 2)
            second_req_contents = client.requests_seen[1]
            model_turn = second_req_contents[1]
            self.assertEqual(model_turn["role"], "model")
            self.assertEqual(model_turn["parts"][0].get("thoughtSignature"), "sig-abc-123")

    def test_gemini_client_endpoint_urls(self) -> None:
        studio = GeminiClient(model="gemini-3.8-flash", api_key="test")
        self.assertEqual(
            studio.endpoint_url(),
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent",
        )
        vertex = GeminiClient(model="gemini-3.8-flash", api_key="test", vertex_express=True)
        self.assertEqual(
            vertex.endpoint_url(),
            "https://aiplatform.googleapis.com/v1beta1/publishers/google/models/gemini-3.8-flash:generateContent",
        )

    def test_gemini_client_retries_on_transient_503(self) -> None:
        sleeps: list[float] = []
        client = GeminiClient(
            model="gemini-3.8-flash",
            api_key="test",
            max_retries=2,
            base_backoff_s=1.5,
            sleep_fn=sleeps.append,
        )

        err_503 = urllib.error.HTTPError(
            url=client.endpoint_url(),
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=io.BytesIO(b'{"error":{"code":503,"status":"UNAVAILABLE"}}'),
        )
        ok_body = json.dumps(
            {
                "candidates": [{"content": {"role": "model", "parts": [{"text": "Recovered"}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2, "totalTokenCount": 12},
            }
        ).encode("utf-8")

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return ok_body

        with mock.patch("urllib.request.urlopen", side_effect=[err_503, _FakeResp()]) as mocked:
            resp = client.generate("sys", [{"role": "user", "parts": [{"text": "hi"}]}], [])

        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(sleeps, [1.5])
        self.assertEqual(resp.text, "Recovered")
        self.assertEqual(resp.usage["total_tokens"], 12)


if __name__ == "__main__":
    unittest.main()
