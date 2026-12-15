from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import mimetypes
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Protocol
import urllib.error
import urllib.request


@dataclass
class LLMResponse:
    text: str
    usage: dict[str, int]
    latency_ms: int
    model: str


class MultimodalClient(Protocol):
    model: str

    def generate(
        self,
        prompt: str,
        image_path: Path | str | None = None,
        system_prompt: str | None = None,
    ) -> LLMResponse: ...


def encode_image_b64(image_path: Path | str) -> tuple[str, str]:
    path = Path(image_path)
    media_type, _ = mimetypes.guess_type(str(path))
    if not media_type:
        media_type = "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode("utf-8")
    return media_type, b64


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
        timeout_s: int = 120,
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
                "Set it in the environment or run with --mock."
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
        prompt: str,
        image_path: Path | str | None = None,
        system_prompt: str | None = None,
    ) -> LLMResponse:
        parts: list[dict[str, Any]] = [{"text": prompt}]
        if image_path is not None:
            media_type, b64 = encode_image_b64(image_path)
            parts.append(
                {
                    "inlineData": {
                        "mimeType": media_type,
                        "data": b64,
                    }
                }
            )

        body: dict[str, Any] = {"contents": [{"role": "user", "parts": parts}]}
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        payload_bytes = json.dumps(body).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        t0 = time.monotonic()
        raw_bytes = b""
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                self.endpoint_url(),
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
        text_chunks = [
            part["text"]
            for part in (raw_content.get("parts") or [])
            if "text" in part and not part.get("thought")
        ]

        usage_meta = data.get("usageMetadata") or {}
        usage = {
            "prompt_tokens": int(usage_meta.get("promptTokenCount", 0)),
            "cached_tokens": int(usage_meta.get("cachedContentTokenCount", 0)),
            "output_tokens": int(usage_meta.get("candidatesTokenCount", 0)),
            "thought_tokens": int(usage_meta.get("thoughtsTokenCount", 0)),
            "total_tokens": int(usage_meta.get("totalTokenCount", 0)),
        }

        return LLMResponse(
            text="\n".join(text_chunks).strip(),
            usage=usage,
            latency_ms=latency_ms,
            model=self.model,
        )


class MockMultimodalClient:
    """Deterministic scripted model for testing the chart-reflection loop at $0."""

    def __init__(self, responses: list[str], model: str = "mock-gemini") -> None:
        self.model = model
        self._responses = list(responses)
        self._index = 0
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        prompt: str,
        image_path: Path | str | None = None,
        system_prompt: str | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "prompt": prompt,
                "image_path": str(image_path) if image_path is not None else None,
                "system_prompt": system_prompt,
            }
        )
        if self._index < len(self._responses):
            text = self._responses[self._index]
            self._index += 1
        else:
            text = ""
        prompt_tokens = max(50, len(prompt) // 4 + (258 if image_path else 0))
        output_tokens = max(20, len(text) // 4)
        return LLMResponse(
            text=text,
            usage={
                "prompt_tokens": prompt_tokens,
                "cached_tokens": 0,
                "output_tokens": output_tokens,
                "thought_tokens": 0,
                "total_tokens": prompt_tokens + output_tokens,
            },
            latency_ms=5,
            model=self.model,
        )


def build_mock_clients(out_v1: Path, out_v2: Path) -> tuple[MockMultimodalClient, MockMultimodalClient]:
    """Build deterministic V1 (plain draft) and V2 (polished grouped bar) mock clients."""
    v1_code = f"""<execute_python>
import matplotlib.pyplot as plt
import pandas as pd

q1 = df[(df['quarter'] == 1) & (df['year'].isin([2024, 2025]))]
summary = q1.groupby(['coffee_name', 'year'])['price'].sum().unstack(fill_value=0)

ax = summary.plot(kind='bar', figsize=(8, 4))
ax.set_title('Q1 Coffee Sales 2024 vs 2025')
ax.set_xlabel('Coffee')
ax.set_ylabel('Sales')
plt.tight_layout()
plt.savefig({str(out_v1)!r}, dpi=300)
plt.close()
</execute_python>"""

    v2_response = (
        json.dumps(
            {
                "feedback": (
                    "V1 has rotated overlapping x-axis drink labels, unsorted categories, "
                    "no currency formatting on the y-axis, and no value annotations. "
                    "Switch to a horizontal grouped bar chart sorted by 2025 revenue, "
                    "add dollar formatting, direct value labels, subtle gridlines, and a clear subtitle."
                )
            }
        )
        + f"""
<execute_python>
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

q1 = df[(df['quarter'] == 1) & (df['year'].isin([2024, 2025]))]
summary = q1.groupby(['coffee_name', 'year'])['price'].sum().unstack(fill_value=0)
for yr in [2024, 2025]:
    if yr not in summary.columns:
        summary[yr] = 0.0
summary = summary.sort_values(by=2025, ascending=True)

y = np.arange(len(summary))
height = 0.36

fig, ax = plt.subplots(figsize=(10, 5.5))
bars_2024 = ax.barh(y - height / 2, summary[2024], height, label='Q1 2024', color='#94a3b8')
bars_2025 = ax.barh(y + height / 2, summary[2025], height, label='Q1 2025', color='#2563eb')

for bar in bars_2024:
    w = bar.get_width()
    ax.text(w + 15, bar.get_y() + bar.get_height() / 2, f"${{w:,.0f}}", va='center', fontsize=8, color='#475569')
for bar in bars_2025:
    w = bar.get_width()
    ax.text(w + 15, bar.get_y() + bar.get_height() / 2, f"${{w:,.0f}}", va='center', fontsize=8, fontweight='bold', color='#1e3a8a')

ax.set_yticks(y)
ax.set_yticklabels(summary.index, fontsize=10)
ax.set_xlabel('Total Revenue (USD)', fontsize=10)
ax.set_title('Q1 Coffee Revenue by Drink: 2024 vs. 2025', fontsize=13, fontweight='bold', pad=12)
ax.xaxis.grid(True, linestyle='--', alpha=0.4)
ax.set_axisbelow(True)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.set_xlim(0, summary[[2024, 2025]].values.max() * 1.18)
ax.legend(frameon=False, loc='lower right')

plt.tight_layout()
plt.savefig({str(out_v2)!r}, dpi=300)
plt.close()
</execute_python>"""
    )
    return (
        MockMultimodalClient([v1_code], model="mock:generator"),
        MockMultimodalClient([v2_response], model="mock:reflector"),
    )
