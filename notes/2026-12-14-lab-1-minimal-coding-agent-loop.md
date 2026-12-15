# Lab 1: Watching a Hand-Rolled Coding Agent Fix a Token Bucket — Live Exchange, Failure Modes & Trade-Offs

*Depth marker: hands-on lab. Code, harness details, & sanitized live exchange: [labs/01-minimal-coding-agent/](../labs/01-minimal-coding-agent/). Run live against Gemini (`gemini-3.8-flash`) as step 1 of the [Day 0 study plan](2026-12-14-day-0-agent-implementation-interview.md).*

## One-Line Takeaway

Running a zero-framework coding-agent loop live against `gemini-3.8-flash` turned abstract control-plane concepts into concrete wire evidence—from transient 503 retries and implicit KV prefix caching to how `thoughtSignature`, constrained tool-call decoding, loop-detection dedup keys, and test-assertion blind spots behave in practice.

## The Setup

- **Target:** A tiny buggy Python token-bucket rate limiter with 3 of 6 unit tests failing (per-minute rate math, missing burst cap, and backwards clock-skew token drain).
- **Harness:** A pure-stdlib ReAct loop with 4 workspace tools (`list_files`, `read_file`, `edit_file`, `run_tests`), per-step state persistence, hard budgets, and an independent `run_tests` verification gate before termination. *(Sandbox rules, output truncation, and `$0` mock tests live in the [lab README](../labs/01-minimal-coding-agent/README.md).)*

## Act 1 — First Contact with Production Reality (Transient 503s & Crash-Safe State)

The first live run died at Step 5 on a transient Gemini `HTTP 503 UNAVAILABLE` (*high demand*) before making a single edit. Two control-plane lessons landed immediately:
1. **Per-step persistence saved Steps 1–4:** Because the harness flushes state after every step, nothing was lost—restarting from scratch was only due to lacking a `--resume` loader, not missing "memory" (see Act 3, Q5).
2. **LLM endpoints need standard cloud retry discipline:** Adding bounded exponential backoff absorbed **two transient 503s** on the next live run without dropping a turn.

## Act 2 — Inside the 12-Step Live Exchange

Sanitized run artifacts: [`exchange.json`](../labs/01-minimal-coding-agent/sample_runs/gemini-3.8-flash/exchange.json) · [`trace.jsonl`](../labs/01-minimal-coding-agent/sample_runs/gemini-3.8-flash/trace.jsonl) · [`task_state.json`](../labs/01-minimal-coding-agent/sample_runs/gemini-3.8-flash/task_state.json) · [`patch.diff`](../labs/01-minimal-coding-agent/sample_runs/gemini-3.8-flash/patch.diff)

| Step | Model `functionCall` | Outcome | Latency | Prompt | Cached | Output | Thought | `thoughtSignature` |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 1 | `run_tests()` | FAIL (3/6) | 16.3s | 499 | 0 | 10 | 15 | 312 chars |
| 2 | `list_files()` | ok | 22.5s | 1,318 | 0 | 10 | 11 | 296 chars |
| 3 | `read_file("tests/test_bucket.py")` | ok | 31.3s | 1,402 | 0 | 22 | 30 | 340 chars |
| 4 | `read_file("limiter/bucket.py")` | ok | 12.4s | 2,788 | 0 | 21 | 22 | 312 chars |
| 5 | `read_file("limiter/config.py")` | ok | 15.2s | 3,531 | 0 | 21 | 75 | 572 chars |
| 6 | `read_file("limiter/__init__.py")` | ok | 8.1s | 4,264 | 1,536 | 21 | 13 | 288 chars |
| 7 | `edit_file("limiter/config.py", ...)` | ok | 38.0s | 4,399 | 2,258 | 97 | **4,365** | **16,504 chars** |
| 8 | `edit_file("limiter/bucket.py", ...)` | ok | 28.0s | 8,897 | 2,831 | 225 | 13 | 280 chars |
| 9 | `run_tests()` | **PASS (6/6)** | 3.0s | 9,171 | **6,870** | 10 | 8 | 268 chars |
| 10 | `read_file("limiter/bucket.py")` | ok (`loop_warning`) | 40.1s | 9,433 | **7,145** | 21 | 46 | 472 chars |
| 11 | `read_file("limiter/config.py")` | ok (`loop_warning`) | 17.8s | 10,203 | **7,414** | 21 | 12 | 276 chars |
| 12 | `run_tests()` | **PASS (6/6)** (`loop_warning`) | 42.7s | 10,887 | **8,183** | 10 | 15 | 288 chars |
| **Total** | **12 steps (`BUDGET_EXCEEDED_TIME`)** | **Code fixed** | **275.6s** | **66,792** | **36,237 (54.3%)** | **489** | **4,625** | — |

### What the Wire Payload Actually Looks Like

Native tool use travels as typed JSON parts in an append-only `contents[]` array alongside static `systemInstruction` and `tools`. Across all 12 steps, `gemini-3.8-flash` never emitted a single `text` part—every turn was purely a `functionCall` paired with a `thoughtSignature` (full 25-turn capture in [`exchange.json`](../labs/01-minimal-coding-agent/sample_runs/gemini-3.8-flash/exchange.json)).

**Step 1 (`contents[0..2]`): Task prompt → Gemini runs tests first and sees 3 failures**

```json
// contents[0] Harness -> Model
{
  "role": "user",
  "parts": [{
    "text": "Fix the failing unit tests in this Python workspace. Inspect the codebase, run tests, make minimal clean edits, and verify that all tests pass."
  }]
}

// contents[1] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": { "name": "run_tests", "args": {}, "id": "call_7161123180917043118" },
    "thoughtSignature": "EucBCuQBAVjVB3vOYznPbs8yIl6+zZJ1...<truncated, 312 chars>"
  }]
}

// contents[2] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "run_tests",
      "id": "call_7161123180917043118",
      "response": {
        "ok": true,
        "passed": false,
        "exit_code": 1,
        "output": "test_clock_skew_backwards_does_not_drain_tokens ... FAIL\ntest_initial_burst_allowed ... ok\ntest_parse_per_minute_spec ... FAIL\ntest_refill_capped_at_burst ... FAIL\n...\nRan 6 tests in 0.002s\n\nFAILED (failures=3)\n"
      }
    }
  }]
}
```

**Step 2 (`contents[3..4]`): Listing the workspace**

```json
// contents[3] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": { "name": "list_files", "args": {}, "id": "call_2622229344994620681" },
    "thoughtSignature": "EtoBCtcBAVjVB3v7UHxkJT17srYWwYCv...<truncated, 296 chars>"
  }]
}

// contents[4] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "list_files",
      "id": "call_2622229344994620681",
      "response": {
        "ok": true,
        "files": [
          "limiter/__init__.py",
          "limiter/bucket.py",
          "limiter/config.py",
          "tests/__init__.py",
          "tests/test_bucket.py"
        ],
        "count": 5
      }
    }
  }]
}
```

**Steps 3–6 (`contents[5..12]`, showing Step 3): Reading tests, then each source file serially**

```json
// contents[5] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": { "name": "read_file", "args": { "path": "tests/test_bucket.py" }, "id": "call_11897606253261418540" },
    "thoughtSignature": "EvwBCvkBAVjVB3ukVFI0zZHQ5hq9OUW+...<truncated, 340 chars>"
  }]
}

// contents[6] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "read_file",
      "id": "call_11897606253261418540",
      "response": {
        "ok": true,
        "path": "tests/test_bucket.py",
        "total_lines": 92,
        "start_line": 1,
        "end_line": 92,
        "content": "1: import unittest\n2: \n3: from limiter import RateLimitConfig, TokenBucket, parse_rate_spec\n...",
        "truncated": false
      }
    }
  }]
}
```

**Step 7 (`contents[13..14]`): 4,365-thought-token planning burst (`thoughtSignature` swells to 16.5 KB) → first edit**

```json
// contents[13] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": {
      "name": "edit_file",
      "args": {
        "path": "limiter/config.py",
        "old_str": "    elif unit == \"m\":\n        # BUG: multiplies by 60 instead of dividing by 60.\n        rate_per_sec = count * 60.0",
        "new_str": "    elif unit == \"m\":\n        rate_per_sec = count / 60.0"
      },
      "id": "call_16848518402958928251"
    },
    "thoughtSignature": "EtZgCtNgAVjVB3smwvP1AB5oNqIPtFQ1...<truncated, 16504 chars>"
  }]
}

// contents[14] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "edit_file",
      "id": "call_16848518402958928251",
      "response": { "ok": true, "path": "limiter/config.py", "message": "Successfully updated limiter/config.py." }
    }
  }]
}
```

**Step 8 (`contents[15..16]`): Second edit (`limiter/bucket.py`, only 13 new thought tokens)**

```json
// contents[15] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": {
      "name": "edit_file",
      "args": {
        "path": "limiter/bucket.py",
        "old_str": "    def _refill(self) -> None:\n        now = float(self.now_fn())\n        # BUG 1: does not guard against backwards clock skew (now < self.last_refill).\n        # BUG 2: does not clamp tokens to self.config.burst.\n        elapsed = now - self.last_refill\n        self.tokens = self.tokens + elapsed * self.config.rate_per_sec\n        self.last_refill = now",
        "new_str": "    def _refill(self) -> None:\n        now = float(self.now_fn())\n        elapsed = max(0.0, now - self.last_refill)\n        self.tokens = min(self.config.burst, self.tokens + elapsed * self.config.rate_per_sec)\n        self.last_refill = now"
      },
      "id": "call_2736810765115620152"
    },
    "thoughtSignature": "Es8BCswBAVjVB3uD6NDuNFp82GFdfIqx...<truncated, 280 chars>"
  }]
}

// contents[16] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "edit_file",
      "id": "call_2736810765115620152",
      "response": { "ok": true, "path": "limiter/bucket.py", "message": "Successfully updated limiter/bucket.py." }
    }
  }]
}
```

**Step 9 (`contents[17..18]`): Re-running tests → all 6 pass**

```json
// contents[17] Model -> Harness
{
  "role": "model",
  "parts": [{
    "functionCall": { "name": "run_tests", "args": {}, "id": "call_2305952299359233003" },
    "thoughtSignature": "EsQBCsEBAVjVB3uTodWiYxGPI1ak95qa...<truncated, 268 chars>"
  }]
}

// contents[18] Harness -> Model
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "run_tests",
      "id": "call_2305952299359233003",
      "response": { "ok": true, "passed": true, "exit_code": 0, "output": "...\nRan 6 tests in 0.001s\n\nOK\n" }
    }
  }]
}
```

**Steps 10 & 12 (`contents[20]`, `contents[24]`): Post-pass double-checking triggers harness-injected `loop_warning`**

```json
// Step 10 (contents[20]): False-positive loop_warning on post-edit read_file
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "read_file",
      "id": "call_15551596881500183914",
      "response": {
        "ok": true,
        "path": "limiter/bucket.py",
        "content": "1: import time\n...",
        "loop_warning": "LOOP_WARNING: read_file with identical arguments was called 2 times. Inspect files or change strategy instead of repeating the same call."
      }
    }
  }]
}

// Step 12 (contents[24]): True-positive loop_warning on redundant run_tests (followed by BUDGET_EXCEEDED_TIME)
{
  "role": "user",
  "parts": [{
    "functionResponse": {
      "name": "run_tests",
      "id": "call_15253618418266419540",
      "response": {
        "ok": true,
        "passed": true,
        "exit_code": 0,
        "output": "...\nRan 6 tests in 0.001s\n\nOK\n",
        "loop_warning": "LOOP_WARNING: run_tests with identical arguments was called 2 times. Inspect files or change strategy instead of repeating the same call."
      }
    }
  }]
}
```

### Three Operational Surprises in the Trace

1. **Fixed at Step 9, timed out at Step 12 (`BUDGET_EXCEEDED_TIME`):** All 6 tests passed at `~175s`, yet the run timed out before finishing:
   - **Over-verification + tail latency:** Serial tool calls and 3 post-pass re-checks (`bucket.py`, `config.py`, `run_tests`) collided with backend queueing and two 503 retries, burning **+100.6s** after the code was already fixed.
   - **Missing deadline propagation:** Step 12 started with 7.2s left under the 240s wall-time cap, but the HTTP client kept a fixed 90s timeout instead of clamping to remaining wall time—overshooting to `275.6s` right before the model could emit a final summary.
   - **Control-plane takeaways:** Clamp per-call RPC timeouts to remaining wall time, expose `budget_remaining` back to the model so it wraps up, and explicitly choose between model-initiated completion vs. harness early-stop once verification passes.
2. **Implicit KV prefix caching kicked in at Step 6 (`4,096`-token floor + ~2k trailing window):** `cached_tokens` was `0` through Step 5 (`499` → `3,531`) despite an identical static prefix every turn, because Gemini 3 enforces a **`4,096`-token minimum input threshold**—below 4k tokens, recomputing prefill beats the HBM/DRAM fragmentation and prefix-aware routing cost of caching tiny KV blocks. Step 6 (`4,264`) immediately hit `1,536` (`3 × 512` block alignment); from Steps 6–12, `prev_prompt − cached_tokens` stayed `~2,000` (trailing recomputation window), reaching a **75% hit rate** (`8,183 / 10,887`) by Step 12 thanks to strictly append-only history. *(Production coding agents usually clear 4k tokens on Step 1 via larger tool schemas and instructions.)*
3. **A subtle bug survived inside a "passing" patch:**

```diff
     def _refill(self) -> None:
         now = float(self.now_fn())
-        elapsed = now - self.last_refill
-        self.tokens = self.tokens + elapsed * self.config.rate_per_sec
+        elapsed = max(0.0, now - self.last_refill)
+        self.tokens = min(self.config.burst, self.tokens + elapsed * self.config.rate_per_sec)
         self.last_refill = now
```

All 6 tests pass, yet `self.last_refill = now` still rewinds on backwards clock skew (`t=10 → t=5`), granting 5s of phantom tokens once the clock recovers (`if now <= self.last_refill: return` avoids this). Test-anchored termination is only as strict as what the tests assert.

## Act 3 — Key Questions & Systems Trade-Offs

### 1. Where did `loop_warning` come from, and why add it if budgets already exist?

- **Two-stage harness circuit breaker:** Injected by our harness directly inside `functionResponse.response` at repeat 2 (preserving Gemini's strict call/response pairing and prefix cache), aborting with `LOOP_DETECTED` at repeat 3 before burning the rest of the token/step budget.
- **Dedup-key bug caught in our own harness:** We mixed `edit_count` into the dedup hash for `run_tests`, but forgot it for `read_file`—so re-reading edited files on Steps 10–11 falsely triggered `loop_warning`. Classic distributed-systems mistake: omitting `generation` / `resourceVersion` from a dedup key.

### 2. How does a stateless next-token model return `functionCall` JSON instead of `text`?

Our client does not prompt for JSON; structured tool calls rely on a three-layer stack:
1. **Post-training:** Native `tools.functionDeclarations` map to special control tokens learned during SFT/RL—next-token sampling chooses between emitting a tool-call token vs. normal prose.
2. **Constrained decoding:** Once a tool-call token fires, the inference engine masks invalid next tokens via a grammar/FSM compiled from the tool's JSON Schema.
3. **API Gateway deserialization:** The gateway strips control tokens from the 1D stream and returns typed `parts[].functionCall` JSON.

**Client invariant:** Only execute explicit `functionCall` objects—never regex-scrape tool calls out of `text` (both a reliability boundary against truncation/parser bugs and a prompt-injection defense).

### 3. Who owns `thoughtSignature` if the model is stateless?

The base model has no idea `thoughtSignature` exists—it is an **encrypted, signed continuation cookie** owned by the **Provider API Gateway / Serving Layer**:

```text
[Agent Harness] -- echoes raw parts + thoughtSignature --> [Provider API Gateway]
                                                             │ Ingress: verify & decrypt -> <thought> tokens
                                                             │ Egress:  intercept <thought> -> encrypt+sign
                                                             ▼ 1D token stream
                                                           [Stateless Model / KV Cache]
```

Empirical proof from our trace:
- **Step 7:** `4,365` `thought_tokens` → `16,504`-char `thoughtSignature` (~12.4 KB).
- **Step 8:** Echoing that part back jumped `prompt_tokens` by **+4,498** (`4,399 → 8,897`) as the server decrypted the thoughts back into context.
- **Step 9:** `cached_tokens` jumped `2,831 → 6,870` once those unpacked thinking tokens entered the KV prefix cache.

### 4. Does `thoughtSignature` blow up, and why keep it client-side?

- **Turn-scoped lifetime:** Echoing is scoped to tool steps within a single user turn; starting a new user turn drops prior reasoning chains.
- **Tokens, not wire bytes, are the real bottleneck:** 4,365 thinking tokens pack into ~12 KB on the wire, whereas `thought_tokens` (`4,625`) outnumbered visible `output_tokens` (`489`) by **9.5×** in context and billing.
- **Long-loop mitigations:** Cap `thinking_budget`, compact state into a fresh turn (trading one cache miss), or opt into a stateful server pointer (`previous_interaction_id`).

| Pattern | Pros | Trade-offs |
|---|---|---|
| **Stateless encrypted blob** (`thoughtSignature`) | Server stays stateless, no session TTL/sticky routing, **self-contained retries & checkpoint forking**, **Zero Data Retention** | Payload & context grow over long single turns; bounded by signing-key rotation / model deprecation |
| **Stateful server pointer** (`previous_interaction_id`) | Tiny requests; server manages state & truncation | Requires server-side persistence, TTLs, and retention policies |

Keeping `thoughtSignature` stateless client-side is a real resilience win: because the client owns the full encrypted reasoning state, an agent can retry after a 503 outage, crash, or long human-approval pause against any backend replica—or fork an earlier checkpoint to compare alternate tool outputs—without worrying about server session expiry.

### 5. Is crash recovery from Step 4 an Agent "Memory" use case?

**No—crash recovery is Checkpointing / Durable Execution, not Long-Term Memory.** The crashed run already saved every byte required to resume from Step 4; only a `--resume` loader was missing.

| Dimension | Checkpointing / Durable Execution | Long-Term Memory (Day 0 Q3) |
|---|---|---|
| **Problem** | Resume an **in-flight run** after crash, 503s, or approval pause | Carry distilled lessons **across separate sessions** |
| **Data** | **Lossless, byte-exact** runtime state (transcript, verbatim `thoughtSignature`, workspace, counters) | **Lossy, high-signal** knowledge (conventions, invariants like "never rewind `last_refill`") |
| **Access** | Exact load by `run_id` | Relevance retrieval (lexical / vector / agentic) |
| **Cloud analogy** | **WAL / Temporal workflow history** | **Knowledge base / wiki** (needs expiry, conflict resolution, anti-poisoning) |

*Distributed-systems hazard when adding `--resume`:* executing a tool before persisting the checkpoint risks **at-least-once duplicate side effects** on crash—the reason production runtimes pair checkpoints with Temporal-style activity boundaries and idempotency keys (Day 0 Q4).

## Concrete Delta Since Day 0

- **Treat LLM calls like flaky RPCs:** Transient 503s hit on Run 1 Step 5; retries + per-step checkpoints + deadline propagation are table stakes.
- **Test suites define the ceiling of termination:** A 6/6 pass still hid a clock-recovery flaw and over-verified itself into a wall-time timeout.
- **Version your dedup keys:** Hashing `(tool, args)` without workspace `edit_count` triggers false loop warnings after edits.
- **Prefix caching has sharp operational edges:** `cached_tokens` stayed `0%` below Gemini 3's 4,096-token floor, then climbed to `75%` behind a ~2k trailing window while `thought_tokens` ran `9.5×` visible output.
