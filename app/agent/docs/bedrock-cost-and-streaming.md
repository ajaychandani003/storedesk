# StoreDesk Bedrock Optimization Guide (Models, Streaming, Caching, Cost & Benchmark)

This document explains all five improvements implemented to make StoreDesk fast, observable, and cost-aware on Amazon Bedrock, **what changed**, **why each change was made**, and **how developers can test and extend it**.

---

## Overview of the 5 Steps

| Step | Goal | Key Files |
|---|---|---|
| **1. Cross-Region Inference Profiles** | Route heavy orchestration to a primary model and fast tool/graph steps to a lightweight model | `app/agent_mcp.py`, `app/agents/*.py`, `app/flows/returns_graph.py` |
| **2. Live CLI Streaming** | Print tokens as they arrive from Bedrock while hiding `<thinking>` tags and tracking TTFT | `app/agents/router.py`, `app/cli.py`, `app/observability.py` |
| **3. Prompt & Tool Caching** | Cache repeated system prompts + tool schemas on Bedrock to cut input token cost | `app/agent_mcp.py`, `app/agents/*.py`, `app/flows/returns_graph.py` |
| **4. Token & Cost Metrics** | Track `input`, `output`, `cache_read`, `cache_write`, TTFT, and USD cost per conversation | `app/metrics.py`, `app/observability.py`, `app/cli.py` |
| **5. 25-Conversation Benchmark** | Compare 25 scripted conversations with and without caching in `reports/cost.md` | `tests/run_25_conversations.py`, `reports/cost.md` |

---

## Step 1: Cross-Region Inference Profile IDs (`app/agent_mcp.py`)

### Why We Changed It
Previously, every agent defaulted to a single model (`apac.amazon.nova-pro-v1:0`) defined across separate files. Using one heavy model for simple lookups and graph classification increases both latency and token cost.

Splitting workloads between a **primary reasoning model** and a **fast lightweight model** via Bedrock cross-region inference profiles improves throughput and lowers cost.

### Live Account Check (Claude vs. Nova)
We tested Anthropic Claude cross-region profiles (`au.anthropic.claude-sonnet-4-6`, `au.anthropic.claude-haiku-4-5-20251001-v1:0`, `us.anthropic.claude-sonnet-4-6`, `us.anthropic.claude-haiku-4-5-20251001-v1:0`) directly against Bedrock `ConverseStream`. All returned `ResourceNotFoundException` because the Anthropic Use Case Details form has not yet been submitted on the AWS account.

We tested **Amazon Nova Pro** and **Amazon Nova Lite** with Strands `ConverseStream` in `ap-southeast-2` — both succeeded immediately and support Bedrock prompt caching.

### What Changed
In `app/agent_mcp.py`, model configuration is centralized and overridable via environment variables:

```python
PRIMARY_MODEL_ID = os.getenv("STORE_DESK_PRIMARY_MODEL_ID", "apac.amazon.nova-pro-v1:0")
FAST_MODEL_ID = os.getenv("STORE_DESK_FAST_MODEL_ID", "apac.amazon.nova-lite-v1:0")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")
```

| Agent / Component | Model Constant | Default Profile ID | Reason |
|---|---|---|---|
| `router` (`app/agents/router.py`) | `PRIMARY_MODEL_ID` | `apac.amazon.nova-pro-v1:0` | Multi-intent routing, session context carryover, final synthesis |
| `policy_checker` (`app/agents/returns.py`) | `PRIMARY_MODEL_ID` | `apac.amazon.nova-pro-v1:0` | Strict compliance checking & structured JSON output |
| `orders_specialist` (`app/agents/orders.py`) | `FAST_MODEL_ID` | `apac.amazon.nova-lite-v1:0` | Fast MCP order lookups (`get_order`, `list_customer_orders`) |
| `product_specialist` (`app/agents/product.py`) | `FAST_MODEL_ID` | `apac.amazon.nova-lite-v1:0` | Fast product search + calculator math |
| `returns_graph` nodes (`app/flows/returns_graph.py`) | `FAST_MODEL_ID` | `apac.amazon.nova-lite-v1:0` | Focused single-step graph nodes (`check_eligibility`, `create_return_label`, `explain_policy`, `escalate_to_human`) |

> **Switching to Claude later:** Once the Anthropic use-case form is approved in AWS Bedrock, you can switch without editing code by setting `STORE_DESK_PRIMARY_MODEL_ID` and `STORE_DESK_FAST_MODEL_ID` (for example, to `au.anthropic.claude-sonnet-4-6` and `au.anthropic.claude-haiku-4-5-20251001-v1:0`).

---

## Step 2: Real-Time Streaming in the CLI (`app/cli.py`, `app/agents/router.py`)

### Why We Changed It
Strands `BedrockModel` uses Bedrock's `ConverseStream` API by default, but `create_router()` previously passed `callback_handler=None`, forcing `app/cli.py` to wait until the entire multi-agent execution finished before printing anything. Also, Nova models often emit `<thinking>...</thinking>` blocks during streaming, which must never appear to end users.

### What Changed
1. **`StreamingTextCallbackHandler` (`app/agents/router.py`):**
   - Consumes streaming `data` chunks and prints them immediately (`flush=True`).
   - Uses a small incremental buffer (`_drain`) to detect `<thinking>` and `</thinking>` across arbitrary chunk boundaries and suppress internal reasoning in real time.
   - Prints `[Consulting <specialist>...]` when `router` invokes a specialist tool.
   - Records **Time-to-First-Token (`ttft_seconds`)** when the first visible customer-facing token is emitted.
   - Supports `stream_to_stdout=False` so automated test runners (`tests/run_25_conversations.py`) can measure TTFT without printing streamed text inline.
2. **CLI integration (`app/cli.py`):**
   - Passes `StreamingTextCallbackHandler(show_tool_status=True)` into `create_router(...)`.
   - Calls `stream_handler.reset()` before each turn and `stream_handler.flush()` after `run_router(...)`.
   - Adds an optional `--trace` flag (off by default in interactive mode so OpenTelemetry JSON spans and Strands `DEBUG` logs don't interrupt streamed replies).
3. **Observability log-level guard (`app/observability.py`):**
   - `configure_observability()` returns early if already initialized so subsequent `run_router()` calls do not overwrite the CLI's quiet logging configuration.

---

## Step 3: Prompt & Tool Prefix Caching (`app/agent_mcp.py`)

### Why We Changed It
Every specialist and router turn resends large static system prompts (including `docs/returns-policy.md`) and JSON tool schemas (`toolConfig`). Caching that static prefix on Bedrock avoids reprocessing thousands of identical tokens on every call.

### Important Bedrock Detail: Amazon Nova vs. Anthropic Claude
Testing directly against Bedrock showed an important provider difference:
- **Amazon Nova** processes `toolConfig` before `system` in the prefix, and **rejects** `cachePoint` inside `toolConfig.tools` (`ValidationException: #/toolConfig/tools/0: extraneous key [cachePoint] is not permitted`). Placing a `cachePoint` at the end of `system` caches **both the tool definitions and the system prompt prefix together** (minimum 1,000 tokens).
- **Anthropic Claude** accepts explicit `cachePoint` blocks after both `toolConfig.tools` and `system`.

### What Changed
Added `create_bedrock_model()` and `is_prompt_caching_enabled()` in `app/agent_mcp.py`:
- Reads `STORE_DESK_PROMPT_CACHING` (`"1"` by default; `"0"` disables caching for baseline comparisons).
- For **Anthropic Claude** IDs, configures `CacheConfig(strategy="auto", tools_ttl=True)`.
- For **Amazon Nova** IDs, configures `CacheConfig(strategy="auto")`, placing the cache checkpoint after `system` (covering `toolConfig + system` cleanly without triggering Strands' tool-cache warning).
- Updated `router.py`, `orders.py`, `product.py`, `returns_graph.py`, and `returns.py` to instantiate models via `create_bedrock_model()`.

---

## Step 4: Token, Cache & Cost Tracking (`app/metrics.py`, `app/observability.py`)

### Why We Changed It
Existing observability only logged `inputTokens`, `outputTokens`, and `totalTokens`. With prompt caching enabled, Bedrock returns four distinct token categories per invocation:
- `inputTokens` (uncached input)
- `outputTokens`
- `cacheReadInputTokens`
- `cacheWriteInputTokens`

Developers need a single place that records all four token counts per agent and converts them into USD using current Bedrock rates.

### What Changed
1. **Created `app/metrics.py`:**
   - `BEDROCK_PRICING` table (USD per 1,000,000 tokens):

     | Base Model | Input | Output | Cache Write | Cache Read |
     |---|---:|---:|---:|---:|
     | `amazon.nova-pro-v1:0` | `$0.80` | `$3.20` | `$0.80` (1.0×) | `$0.20` (75% off) |
     | `amazon.nova-lite-v1:0` | `$0.06` | `$0.24` | `$0.06` (1.0×) | `$0.015` (75% off) |
     | `amazon.nova-micro-v1:0` | `$0.035` | `$0.14` | `$0.035` (1.0×) | `$0.00875` (75% off) |
     | `anthropic.claude-sonnet-4-6` | `$3.00` | `$15.00` | `$3.75` (1.25×) | `$0.30` (90% off) |
     | `anthropic.claude-haiku-4-5-20251001-v1:0` | `$1.00` | `$5.00` | `$1.25` (1.25×) | `$0.10` (90% off) |

   - `normalize_model_id()` strips cross-region prefixes (`apac.`, `au.`, `us.`, `eu.`, `global.`).
   - `calculate_cost_usd()` computes exact USD cost from the four token buckets.
   - `ConversationMetrics` and `AgentTokenMetrics` accumulate per-agent and per-conversation tokens, TTFT, and cost (`format_summary()`, `to_dict()`).
2. **Updated `app/observability.py`:**
   - `RunTrace` wraps `ConversationMetrics`.
   - `StoreDeskObservabilityHook` extracts each agent's `model_id` and Bedrock usage (`inputTokens`, `outputTokens`, `cacheReadInputTokens`, `cacheWriteInputTokens`) and logs `[Agent End] ... | cache_read=... | cache_write=... | cost=$...`.
3. **Updated `app/cli.py`:**
   - Wraps each interactive turn in `trace_run()` and prints `[Metrics] calls=... | input=... | output=... | cache_read=... | cache_write=... | cost=$... | ttft=...s` below every streamed answer.
4. **Added unit tests (`tests/test_metrics.py`):**
   - Verifies prefix normalization, Nova Pro/Lite cost conversion math, and multi-agent aggregation.

---

## Step 5: 25-Conversation Benchmark & Cost Report (`tests/run_25_conversations.py`, `reports/cost.md`)

### Why We Changed It
To prove prompt caching and model tiering work end-to-end across all intents, we upgraded `tests/run_25_conversations.py` to support `--compare-cache` and `--quiet-traces`, measuring real TTFT via `StreamingTextCallbackHandler(stream_to_stdout=False)` and generating `reports/cost.md`.

### Observed Results (`reports/cost.md`)
Running all 25 scripted conversations (`T01`–`T25`) **without caching** vs. **with caching**:

| Metric | Without Caching | With Caching | Difference |
|---|---:|---:|---:|
| Pass Rate | 23 / 25 | **25 / 25** | +2 PASS |
| **Avg Cost / Conversation** | **$0.004497** | **$0.003027** | **-$0.001470 (-32.7%)** |
| **Total Cost (25 Conversations)** | **$0.112435** | **$0.075667** | **-$0.036768** |
| **Avg TTFT** | 10.59s | 14.43s | +3.84s *(two latency spikes on `T14`/`T21`; warm simple lookups like `T01` dropped `8.39s -> 5.55s`)* |
| Avg Model Calls | 5.76 | 5.32 | -0.44 |
| Avg Uncached Input Tokens | 9,338.9 | 121.6 | -9,217.3 |
| Avg Cache-Read Tokens | 0.0 | 8,165.3 | +8,165.3 |
| Avg Cache-Write Tokens | 0.0 | 5,118.6 | +5,118.6 |

*(Raw per-conversation JSON data is saved in `reports/cost_comparison.json` and `reports/v0.2_results.json`.)*

---

## Quick Verification Commands

### 1. Run Offline Unit Tests
```powershell
.\venv\Scripts\Activate.ps1
python -m unittest tests.test_metrics tests.test_returns_graph tests.test_session_resume -v
```

### 2. Run Interactive Streaming CLI with Metrics
```powershell
# Terminal 1
python -m store_mcp.http_server

# Terminal 2
python -m app.cli --session demo-cost
```

### 3. Re-Run the 25-Conversation Cache Comparison Benchmark
```powershell
python -m tests.run_25_conversations --compare-cache --quiet-traces
```
