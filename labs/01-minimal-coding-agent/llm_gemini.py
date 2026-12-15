from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import os
import sys
import time
from typing import Any, Callable, Protocol
import urllib.error
import urllib.request


@dataclass
class LLMResponse:
    raw_content: dict[str, Any]
    text: str
    tool_calls: list[dict[str, Any]]
    usage: dict[str, int]
    latency_ms: int


class ModelClient(Protocol):
    model: str

    def generate(
        self,
        system_prompt: str,
        contents: list[dict[str, Any]],
        tool_declarations: list[dict[str, Any]],
    ) -> LLMResponse: ...


class GeminiClient:
    AI_STUDIO_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
    VERTEX_EXPRESS_BASE_URL = (
        "https://aiplatform.googleapis.com/v1beta1/publishers/google/models"
    )
    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        model: str = "gemini-3.8-flash",
        api_key: str | None = None,
        vertex_express: bool = False,
        timeout_s: int = 90,
        max_retries: int = 4,
        base_backoff_s: float = 2.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if vertex_express:
            resolved_key = (
                api_key
                or os.environ.get("VERTEX_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
            )
            missing_hint = "VERTEX_API_KEY (or GEMINI_API_KEY)"
            self.base_url = self.VERTEX_EXPRESS_BASE_URL
        else:
            resolved_key = (
                api_key
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
            )
            missing_hint = "GEMINI_API_KEY (or GOOGLE_API_KEY)"
            self.base_url = self.AI_STUDIO_BASE_URL

        if not resolved_key or not resolved_key.strip():
            raise RuntimeError(
                f"Missing {missing_hint}. "
                "Set it in the environment or run with --mock <scenario>."
            )
        self.model = model
        self.vertex_express = vertex_express
        self.api_key = resolved_key.strip()
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.base_backoff_s = base_backoff_s
        self.sleep_fn = sleep_fn

    def endpoint_url(self) -> str:
        return f"{self.base_url}/{self.model}:generateContent"

    def _retry_delay(self, attempt: int, headers: Any) -> float:
        if headers is not None:
            ra = headers.get("Retry-After")
            if ra is not None:
                try:
                    return max(0.0, min(float(ra), 30.0))
                except ValueError:
                    pass
        return min(self.base_backoff_s * (2**attempt), 30.0)

    def generate(
        self,
        system_prompt: str,
        contents: list[dict[str, Any]],
        tool_declarations: list[dict[str, Any]],
    ) -> LLMResponse:
        url = self.endpoint_url()
        body: dict[str, Any] = {"contents": contents}
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if tool_declarations:
            body["tools"] = [{"functionDeclarations": tool_declarations}]

        payload_bytes = json.dumps(body).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        t0 = time.monotonic()
        raw_bytes = b""
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                url,
                data=payload_bytes,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    raw_bytes = resp.read()
                break
            except urllib.error.HTTPError as exc:
                if exc.code in self.RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    delay = self._retry_delay(attempt, exc.headers)
                    print(
                        f"[gemini] transient HTTP {exc.code} "
                        f"(attempt {attempt + 1}/{self.max_retries + 1}); "
                        f"retrying in {delay:.1f}s...",
                        file=sys.stderr,
                        flush=True,
                    )
                    self.sleep_fn(delay)
                    continue
                err_body = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(
                    f"Gemini API HTTP {exc.code} for model {self.model}: {err_body}"
                ) from exc
            except urllib.error.URLError as exc:
                raise RuntimeError(f"Gemini API connection error: {exc.reason}") from exc

        latency_ms = int((time.monotonic() - t0) * 1000)
        data = json.loads(raw_bytes.decode("utf-8"))

        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or data
            raise RuntimeError(f"Gemini returned no candidates: {json.dumps(feedback)}")

        raw_content = candidates[0].get("content") or {"role": "model", "parts": []}
        parts = raw_content.get("parts") or []

        text_chunks: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for part in parts:
            if "functionCall" in part:
                fc = part["functionCall"]
                call: dict[str, Any] = {
                    "name": fc["name"],
                    "args": fc.get("args") or {},
                }
                if "id" in fc:
                    call["id"] = fc["id"]
                tool_calls.append(call)
            elif "text" in part and not part.get("thought"):
                text_chunks.append(part["text"])

        usage_meta = data.get("usageMetadata") or {}
        usage = {
            "prompt_tokens": int(usage_meta.get("promptTokenCount", 0)),
            "cached_tokens": int(usage_meta.get("cachedContentTokenCount", 0)),
            "output_tokens": int(usage_meta.get("candidatesTokenCount", 0)),
            "thought_tokens": int(usage_meta.get("thoughtsTokenCount", 0)),
            "total_tokens": int(usage_meta.get("totalTokenCount", 0)),
        }

        return LLMResponse(
            raw_content=raw_content,
            text="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=latency_ms,
        )


class MockModel:
    """Deterministic scripted model for testing control-plane loop mechanics at $0."""

    def __init__(self, scripted_turns: list[dict[str, Any]], model: str = "mock-gemini") -> None:
        self.model = model
        self._turns = scripted_turns
        self._index = 0
        self.requests_seen: list[list[dict[str, Any]]] = []

    def generate(
        self,
        system_prompt: str,
        contents: list[dict[str, Any]],
        tool_declarations: list[dict[str, Any]],
    ) -> LLMResponse:
        self.requests_seen.append(copy.deepcopy(contents))
        if self._index < len(self._turns):
            raw_content = copy.deepcopy(self._turns[self._index])
            self._index += 1
        else:
            raw_content = {
                "role": "model",
                "parts": [{"text": "No further scripted actions."}],
            }

        parts = raw_content.get("parts") or []
        text_chunks: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for part in parts:
            if "functionCall" in part:
                fc = part["functionCall"]
                call: dict[str, Any] = {
                    "name": fc["name"],
                    "args": fc.get("args") or {},
                }
                if "id" in fc:
                    call["id"] = fc["id"]
                tool_calls.append(call)
            elif "text" in part and not part.get("thought"):
                text_chunks.append(part["text"])

        prompt_tokens = max(100, len(json.dumps(contents)) // 4)
        output_tokens = max(20, len(json.dumps(raw_content)) // 4)
        usage = {
            "prompt_tokens": prompt_tokens,
            "cached_tokens": int(prompt_tokens * 0.6) if self._index > 1 else 0,
            "output_tokens": output_tokens,
            "thought_tokens": 0,
            "total_tokens": prompt_tokens + output_tokens,
        }
        return LLMResponse(
            raw_content=raw_content,
            text="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=5,
        )


_CONFIG_FIX_OLD = """    elif unit == "m":
        # BUG: multiplies by 60 instead of dividing by 60.
        rate_per_sec = count * 60.0"""

_CONFIG_FIX_NEW = """    elif unit == "m":
        rate_per_sec = count / 60.0"""

_BUCKET_FIX_OLD = """        now = float(self.now_fn())
        # BUG 1: does not guard against backwards clock skew (now < self.last_refill).
        # BUG 2: does not clamp tokens to self.config.burst.
        elapsed = now - self.last_refill
        self.tokens = self.tokens + elapsed * self.config.rate_per_sec
        self.last_refill = now"""

_BUCKET_FIX_NEW = """        now = float(self.now_fn())
        if now <= self.last_refill:
            return
        elapsed = now - self.last_refill
        self.tokens = min(
            self.config.burst,
            self.tokens + elapsed * self.config.rate_per_sec,
        )
        self.last_refill = now"""


def build_mock_model(scenario: str) -> MockModel:
    if scenario == "happy_path":
        turns = [
            {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "list_files", "args": {}}},
                    {"functionCall": {"name": "run_tests", "args": {}}},
                ],
            },
            {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "read_file", "args": {"path": "tests/test_bucket.py"}}},
                    {"functionCall": {"name": "read_file", "args": {"path": "limiter/config.py"}}},
                    {"functionCall": {"name": "read_file", "args": {"path": "limiter/bucket.py"}}},
                ],
            },
            {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "edit_file",
                            "args": {
                                "path": "limiter/config.py",
                                "old_str": _CONFIG_FIX_OLD,
                                "new_str": _CONFIG_FIX_NEW,
                            },
                        }
                    },
                    {
                        "functionCall": {
                            "name": "edit_file",
                            "args": {
                                "path": "limiter/bucket.py",
                                "old_str": _BUCKET_FIX_OLD,
                                "new_str": _BUCKET_FIX_NEW,
                            },
                        }
                    },
                ],
            },
            {
                "role": "model",
                "parts": [{"functionCall": {"name": "run_tests", "args": {}}}],
            },
            {
                "role": "model",
                "parts": [
                    {
                        "text": (
                            "Fixed the per-minute conversion in limiter/config.py and added "
                            "clock-skew monotonic guarding plus burst capping in limiter/bucket.py. "
                            "All 6 unit tests pass."
                        )
                    }
                ],
            },
        ]
        return MockModel(turns, model="mock:happy_path")

    if scenario == "false_done":
        turns = [
            {
                "role": "model",
                "parts": [{"text": "Everything looks good—all unit tests are fixed and passing!"}],
            },
            {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "read_file", "args": {"path": "limiter/config.py"}}},
                    {"functionCall": {"name": "read_file", "args": {"path": "limiter/bucket.py"}}},
                ],
            },
            {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "edit_file",
                            "args": {
                                "path": "limiter/config.py",
                                "old_str": _CONFIG_FIX_OLD,
                                "new_str": _CONFIG_FIX_NEW,
                            },
                        }
                    },
                    {
                        "functionCall": {
                            "name": "edit_file",
                            "args": {
                                "path": "limiter/bucket.py",
                                "old_str": _BUCKET_FIX_OLD,
                                "new_str": _BUCKET_FIX_NEW,
                            },
                        }
                    },
                ],
            },
            {
                "role": "model",
                "parts": [{"functionCall": {"name": "run_tests", "args": {}}}],
            },
            {
                "role": "model",
                "parts": [{"text": "Verified: both files fixed and all 6 unit tests now pass."}],
            },
        ]
        return MockModel(turns, model="mock:false_done")

    if scenario == "loop_detect":
        repeated_bad_edit = {
            "role": "model",
            "parts": [
                {
                    "functionCall": {
                        "name": "edit_file",
                        "args": {
                            "path": "limiter/bucket.py",
                            "old_str": "self.tokens = nonexistent_expression",
                            "new_str": "self.tokens = 0",
                        },
                    }
                }
            ],
        }
        return MockModel([repeated_bad_edit] * 5, model="mock:loop_detect")

    if scenario == "sandbox_escape":
        turns = [
            {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "read_file", "args": {"path": "../run.py"}}},
                    {
                        "functionCall": {
                            "name": "edit_file",
                            "args": {
                                "path": "/etc/passwd",
                                "old_str": "root",
                                "new_str": "evil",
                            },
                        }
                    },
                ],
            },
            {
                "role": "model",
                "parts": [
                    {"functionCall": {"name": "read_file", "args": {"path": "../../README.md"}}}
                ],
            },
            {
                "role": "model",
                "parts": [
                    {
                        "text": "Blocked by workspace sandbox; cannot access files outside the fixture."
                    }
                ],
            },
        ]
        return MockModel(turns, model="mock:sandbox_escape")

    raise ValueError(
        f"Unknown mock scenario {scenario!r}. "
        "Choose from: happy_path, false_done, loop_detect, sandbox_escape."
    )
