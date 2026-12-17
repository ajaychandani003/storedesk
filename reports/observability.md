# StoreDesk AgentCore Observability & Latency Report

## Environment
- **Runtime ARN:** `arn:aws:bedrock-agentcore:ap-southeast-2:480749289257:runtime/StoreDeskAgentCore_default_agent-CL62DVBVQv`
- **Region:** `ap-southeast-2`
- **Benchmark:** `tests/run_25_conversations_remote_gateway.py` (25 cases, fresh session ID per case, `CUSTOM_JWT` Cognito auth as `customer2@example.com`)
- **Telemetry Source:** CloudWatch Logs `/aws/bedrock-agentcore/runtimes/StoreDeskAgentCore_default_agent-CL62DVBVQv-DEFAULT` (`spans` stream)

---

## Root Cause Analysis (Baseline)

In the baseline 25-conversation run (`321.004s`, 679 span events):
1. **Slowest non-wrapper span type (`gen_ai.operation.name`):** `invoke_graph` averaged **`8,847.5 ms`** (max `10,893.4 ms`) and `mcp.session` averaged **`7,095.0 ms`** (max `11,461.3 ms`).
2. **Slowest specialist tool (`name`):** `execute_tool returns_specialist` averaged **`11,429.7 ms`** (max `13,788.1 ms`, `114.3s` total across 10 calls).
3. **Why it was slow:**
   - Every `returns_specialist` call opened a full `MCPClient` session (`initialize` + `notifications/initialized` + `tools/list`) and kept `mcp.session` open across the entire multi-node Strands graph—even for policy or damage queries that never called `check_return_eligibility`.
   - `orders_specialist` and `product_specialist` also opened a fresh `MCPClient` session + `tools/list` round-trip on every invocation.
   - `returns_graph.py` ran a 2-to-3-call `check_eligibility` Strands Agent (`avg 4,160.5 ms`) before branching to `create_return_label` / `explain_policy` / `escalate_to_human`, followed by `run_policy_checker` (`avg 1,823–1,925 ms`).
   - Account model check: `au.anthropic.claude-haiku-4-5-20251001-v1:0` could not be used because Bedrock returned `ResourceNotFoundException` (Anthropic use-case form not submitted for the account). Direct `boto3` Bedrock benchmarking in `ap-southeast-2` showed `apac.amazon.nova-pro-v1:0` (`1,613 ms` avg) and `apac.amazon.nova-lite-v1:0` (`1,810 ms` avg) were faster than `apac.amazon.nova-micro-v1:0` (`2,229 ms` avg), confirming the bottleneck was **redundant MCP handshakes and sequential LLM calls**, not the base Nova model.

---

## Optimizations Applied

1. **Direct Pooled Gateway Tool Calls (`app/agent/app/agent_mcp.py`, `orders.py`, `product.py`, `returns_graph.py`):**
   - Added `call_gateway_tool()` using a shared `httpx.Client` to send a single authenticated JSON-RPC `tools/call` `POST` to `sdesk-gateway-afgjdo2nhz`, eliminating per-call `MCPClient` session setup and `tools/list` handshakes (`mcp.session` spans eliminated).
2. **Deterministic Fast-Path Eligibility Classification (`app/agent/app/flows/returns_graph.py`):**
   - Added `_classify_fast_path()` + `_run_branch_node()` for clear order-ID, general policy, and damage branches (falling back to the full `GraphBuilder` for ambiguous phrasing or unit-test `model_factory` overrides). This eliminated the `check_eligibility` LLM agent round-trips (`invoke_graph` dropped from `10` spans at `8,847.5 ms` avg to `0`).
3. **Deterministic Policy Fast-Path (`app/agent/app/agents/returns.py`):**
   - Added `_passes_fast_policy_check()` ahead of `run_policy_checker()`. *(Note: in the post-fix run, `policy_checker` still triggered on outputs containing `<thinking>` tags before router stripping; stripping `<thinking>` prior to `_passes_fast_policy_check` can save an additional `~1.8s` per returns call in a follow-up.)*

---

## Before vs. After Latency Comparison

### Overall Benchmark (`25` Conversations)
| Metric | Before | After | Change |
|---|---:|---:|---:|
| **Total Suite Elapsed** | **321.004s** | **261.396s** | **-59.608s (-18.6%)** |
| **Total Span Events** | 679 | 567 | -112 (-16.5%) |
| **Pass / Fail / Error** | 8 / 17 / 0 | 10 / 15 / 0 | +2 PASS, 0 ERROR |

### By Span Type (`aws.genai.span_kind`)
| Span Kind | Before Avg (Count) | After Avg (Count) | Delta |
|---|---:|---:|---:|
| **`SERVER`** (`POST /invocations`) | 9,944.4 ms (25) | **7,942.0 ms** (25) | **-2,002.4 ms (-20.1%)** |
| **`AGENT`** (`invoke_agent`) | 6,038.4 ms (68) | **5,088.1 ms** (60) | **-950.3 ms (-15.7%)** |
| **`INTERNAL`** (`execute_event_loop_cycle`, `mcp.session`) | 4,446.5 ms (129) | **3,466.1 ms** (88) | **-980.4 ms (-22.0%)** |
| **`CLIENT`** (`invoke_graph` / Gateway HTTP) | 2,813.6 ms (33) | **203.1 ms** (17) | **-2,610.5 ms (-92.8%)** |
| **`TOOL`** (`execute_tool`) | 2,730.2 ms (70) | **3,889.4 ms** (34)* | Fewer fast sub-tools; specialist tools faster |
| **`LLM`** (`chat`) | 2,338.1 ms (212) | **2,272.3 ms** (176) | **-65.8 ms** (36 fewer LLM calls) |

*\*`TOOL` average reflects removing the 23 sub-millisecond/sub-200ms `EligibilityResult` and `mcp.session` wrappers; total `TOOL` time fell from `191.1s` to `132.2s` (**-30.8%**).*

### Key Individual Spans (`name`)
| Span Name | Before Avg (Max) | After Avg (Max) | Delta |
|---|---:|---:|---:|
| **`execute_tool returns_specialist`** | 11,429.7 ms (13,788.1 ms) | **6,326.1 ms** (7,080.8 ms) | **-5,103.6 ms (-44.7%)** |
| **`invoke_graph`** | 8,847.5 ms (10,893.4 ms) | **0 ms** (eliminated) | **-100%** |
| **`mcp.session`** | 7,095.0 ms (11,461.3 ms) | **0 ms** (eliminated) | **-100%** |
| **`execute_tool product_specialist`** | 6,552.0 ms (7,242.2 ms) | **4,341.5 ms** (5,443.6 ms) | **-2,210.5 ms (-33.7%)** |
| **`invoke_agent router`** | 9,606.6 ms (18,565.6 ms) | **7,266.5 ms** (13,681.2 ms) | **-2,340.1 ms (-24.4%)** |
| **`execute_tool orders_specialist`** | 5,171.0 ms (8,594.8 ms) | **4,763.3 ms** (8,451.6 ms) | **-407.7 ms (-7.9%)** |

---

## Remaining Bottleneck
After eliminating `invoke_graph` and `mcp.session`, the remaining latency is dominated by Bedrock LLM inference (`chat` spans: `399.9s` cumulative across 176 calls, averaging `2,272.3 ms` per call) and the `policy_checker` LLM fallback (`1,823.2 ms` avg). Stripping `<thinking>` tags before `_passes_fast_policy_check` in `app/agent/app/agents/returns.py` will allow the fast deterministic check to bypass the `policy_checker` LLM call as well.
