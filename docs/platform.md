# StoreDesk AgentCore Platform Architecture, Cost, and 100× Scaling Plan

**Version:** `v0.3`  
**Region:** `ap-southeast-2` (Asia Pacific – Sydney)  
**Runtime ID:** `StoreDeskAgentCore_default_agent-CL62DVBVQv`  
**Gateway ID:** `sdesk-gateway-afgjdo2nhz` (`sdesk-tools` target `RTFHZGDEQH`)  
**Memory ID:** `StoreDeskAgentCore_default_StoreDeskMemory-BddHgC3b7M`  
**Guardrail ID:** `gn3ctfl54vpd` (Version `5`)  
**Cognito User Pool:** `ap-southeast-2_H947VdTfp` (Client `2kv0te1ve8vfgt23hed22agq8f`)

---

## 1. What Each AgentCore & Bedrock Service Does for StoreDesk

| Service | StoreDesk Resource / Module | Role in StoreDesk |
|---|---|---|
| **AgentCore Runtime** | `StoreDeskAgentCore_default_agent-CL62DVBVQv` (`agentcore/agentcore.json`, `app/agent/app/runtime.py`) | Serverless Python 3.14 microVM hosting the FastAPI/AgentCore entrypoint (`POST /invocations`), Strands Router (`router.py`), specialist agents (`orders.py`, `product.py`, `returns.py`, `insights.py`), and `returns_graph.py`. Enforces `CUSTOM_JWT` Cognito validation at the edge and forwards `Authorization` via `requestHeaderAllowlist`. |
| **AgentCore Identity + Cognito** | User Pool `ap-southeast-2_H947VdTfp`, `app/agent/app/gateway_auth.py` | Authenticates every runtime and gateway request (unauthenticated calls fail with `HTTP 401`). Extracts verified JWT claims (`email` for Memory actor scoping and Gateway order isolation; `cognito:groups` to restrict `insights_agent` exclusively to callers in the `"staff"` group). |
| **AgentCore Gateway** | `sdesk-gateway-afgjdo2nhz`, interceptor `storedesk-auth-interceptor`, target `sdesk-tools` (`lambda/storedesk-tools/lambda_function.py`, `app/agent/app/agent_mcp.py`) | Sole tool plane for customer, order, product, calculator, return-eligibility, return-label, and refund tools (`get_order`, `list_customer_orders`, `search_products`, `check_return_eligibility`, `create_mock_return_label`, `calculate_order_refund`, `calculator`). Invoked directly over HTTP JSON-RPC (`call_gateway_tool`) with `x-customer-email` injected from the validated JWT so customers can never access another customer's orders. |
| **AgentCore Memory** | `StoreDeskMemory` (`StoreDeskAgentCore_default_StoreDeskMemory-BddHgC3b7M`, `runtime.py`) | Stores short-term session events (`create_event` / `list_events`) and asynchronously extracts long-term cross-session strategies: `SUMMARIZATION` (`/summaries/{actorId}/{sessionId}`) and `USER_PREFERENCE` (`/users/{actorId}/preferences`) with 30-day expiry. Keys `actorId` by `sha256(email)` from the caller JWT, injects prior context into `<memory>` before Router execution, and skips saving Guardrail-blocked adversarial prompts. |
| **AgentCore Code Interpreter** | AWS-managed `CodeInterpreter` (`app/agent/app/agents/insights.py`) | Isolated Python execution sandbox accessible only to `"staff"` callers via `insights_agent`. Executes `pandas` and `matplotlib` analysis on uploaded `orders.csv` exports (e.g., *"returns by reason last month"*) and returns `chart.png` base64 outputs cleanly. |
| **AgentCore Observability** | OpenTelemetry (`otel-rt-logs`), AWS X-Ray, CloudWatch (`app/agent/app/observability.py`) | Propagates unified distributed trace IDs (`trace_id`) across every hop: `Runtime (/invocations)` → `invoke_agent router` → specialist agents → `Bedrock GetPrompt` / `BedrockRuntime ConverseStream` → `Gateway (/mcp)` → `Lambda sdesk-tools`, plus per-agent token/cost metrics (`[Agent End]`). |
| **Bedrock Guardrails & Prompts** | Guardrail `gn3ctfl54vpd` v5; Prompts `B7ZA0UQGT7:3`, `CG73BWOORI:1`, `IBDZWP5F8E:1` (`prompt_manager.py`) | Guardrail enforces prompt-injection defense, topic denials, word filters, and PII redaction (`10/10` adversarial tickets blocked in remote verification). Bedrock Prompt Management serves cached (`lru_cache`) system prompts for Router, Orders, and Product specialists alongside Bedrock prompt caching. |

---

## 2. End-to-End Request Flow

```text
Caller (Cognito IdToken JWT)
  │
  ▼ HTTPS POST /invocations (401 if missing/invalid JWT)
AgentCore Runtime (runtime.py)
  ├─► AgentCore Identity / JWT Claims (email + cognito:groups)
  ├─► AgentCore Memory (list_events + retrieve summaries & preferences)
  ├─► Bedrock GetPrompt (cached) + BedrockRuntime (Nova Pro Router + Guardrail v5)
  │     ├──► orders_specialist / product_specialist / returns_graph (Nova Lite)
  │     │      └─► AgentCore Gateway (POST /mcp) ──► Auth Interceptor ──► Lambda sdesk-tools
  │     └──► insights_agent (staff group only) ──► AgentCore Code Interpreter (orders.csv → chart.png)
  └─► AgentCore Memory (create_event, skipped if blocked by Guardrail)
```

---

## 3. Cost per 1,000 Conversations

Calculated from **live CloudWatch/OTel telemetry** across the verified 25-conversation authenticated benchmark (`reports/checkpoint_verification.json` and `reports/agentcore_cost.md`, scaled ×40):

| Component | Measured (25 Conv) | Scaled (1,000 Conv) | Cost / 1,000 Conv | Cost / Conv |
|---|---|---|---:|---:|
| **Bedrock LLM Inference** | `96` calls (`49` Nova Pro, `47` Nova Lite; `4,132` uncached in, `11,906` out, `121,557` cache read, `76,404` cache write) | `3,840` calls | **$3.3178** | `$0.00332` |
| **Bedrock Guardrail (`gn3ctfl54vpd` v5)** | `345` text units (evaluated across all 96 internal LLM calls) | `13,800` text units @ `$0.40/1k` | **$5.5200** | `$0.00552` |
| **AgentCore Memory (`StoreDeskMemory`)** | `50` LTM retrieves, `23` event writes, `~16 KB` STM text | `2,000` retrieves + `~1,500` LTM records/mo + STM | **$2.1280** | `$0.00213` |
| **AgentCore Runtime (v2 Arm est.)** | `257.79s` wall (`10.31s`/conv; ~95% I/O wait) | `~0.143` active vCPU-hr + `~18.1` GB-hr (incl. 120s idle RAM) | **$0.3241** | `$0.00032` |
| **AgentCore Gateway (`sdesk-gateway`)** | `28` `POST /mcp` calls | `1,120` invocations @ `$0.005/1k` | **$0.0056** | `$0.00001` |
| **AWS Lambda (`sdesk-tools`)** | `10.89 ms` avg billed (`256 MB` allocated, `34 MB` peak) | `1,120` executions | **$0.0003** | `$0.00000` |
| **Total All-In (Current Deployed Config)** | | | **$11.2958** | **$0.01130** |

> **Key cost finding:** Bedrock Guardrails currently account for **48.9% (`$5.52 / 1,000`)** of total spend because `create_bedrock_model()` attaches `guardrailConfig` to every internal specialist call (`96` calls = `345` text units). Moving Guardrails to the **customer boundary only** (`53` text units / 25 conv = `2,120` / 1,000) reduces Guardrail cost to **`$0.8480`**, bringing total cost down to **`$6.6238` per 1,000 conversations** (**-41.4%**).

---

## 4. What Would Change at 100× Traffic

At **100× traffic** (e.g., 100,000+ conversations/day and higher concurrent bursts), the current prototype architecture hits specific cost, state, concurrency, and quota bottlenecks. These six changes would be prioritized:

1. **Move Guardrails to the Ingress/Egress Boundary (Cost: -41%)**
   - Stop attaching `guardrailConfig` inside `create_bedrock_model()` on internal specialist hops (`orders_specialist`, `product_specialist`, `check_eligibility`, `create_return_label`, `policy_checker`).
   - Run `ApplyGuardrail` once on raw customer input before invoking the Router and once on the final reply before returning it to the client (plus output PII masking where needed). Saves `~$467` per 100,000 conversations and reduces per-hop latency.

2. **Down-Tier or Hybridize the Router Model (LLM Cost: -70%+)**
   - `router` (`apac.amazon.nova-pro-v1:0`) currently drives **88.6% of LLM cost** (`$0.0735` of `$0.0829` across 25 conversations).
   - At 100× traffic, replace `Nova Pro` on `router` with a lightweight intent classifier / `Nova Lite` (reserving `Nova Pro` only for multi-intent synthesis or escalated disputes) and expand deterministic fast paths like `_classify_fast_path` and `_passes_fast_policy_check`.

3. **Replace `store_data.json` in Lambda with DynamoDB + Provisioned Concurrency**
   - Loading a static JSON file (`store_data.json`) in `sdesk-tools` does not support concurrent mutations, real-time order updates, or multi-million-row catalogs.
   - Move `customers`, `orders`, and `products` into **Amazon DynamoDB** (with a `customer_email` partition/GSI for `O(1)` owned-order queries and conditional writes for real returns) and enable **Lambda Provisioned Concurrency** to eliminate cold starts (`98 ms` init) under burst load.

4. **Gate `StoreDeskMemory` Calls Instead of Running on Every Turn**
   - Unconditionally calling `list_events` + `2 × retrieve_memories` + `create_event` on every single turn costs **`$2.13 / 1,000`** (`~$213` per 100,000 conversations) and adds `~400–600 ms` per turn even for stateless one-shot lookups or greetings.
   - Only fetch LTM preferences/summaries when starting/resuming personalization-relevant intents, consolidate namespaces so 1 retrieval replaces 2, and tighten LTM record extraction/TTL rules so 30-day record storage doesn't grow linearly without value.

5. **Remove Local `/tmp` `FileSessionManager` State for Horizontal Scale-Out**
   - `router.py` currently uses `FileSessionManager` rooted in `/tmp/storedesk/sessions`. At 100× traffic, requests scale horizontally across many independent microVMs, making local `/tmp` state unavailable across invocations.
   - Rely exclusively on AgentCore Memory (short-term `list_events`) or an external shared session store (DynamoDB / Redis / S3) for multi-turn state, and lower `idleRuntimeSessionTimeout` (`900s` → `120–300s`) so idle RAM charges drop when sessions finish.

6. **Right-Size Observability Sampling & Bedrock Quotas**
   - Disable Strands `DEBUG` stdout payload logging (`request=<...>` dumps in `otel-rt-logs`) in production — at 100× volume, CloudWatch Logs ingestion and storage can easily exceed Runtime compute spend. Keep structured `[Agent End]` EMF metrics and sample X-Ray traces (e.g., `5–10%` baseline + `100%` errors/guardrail blocks/high latency).
   - Request higher Bedrock `ap-southeast-2` TPM/RPM service quotas (or use `global.` cross-region inference profiles / Provisioned Throughput) so concurrent multi-agent fan-out does not throttle under peak bursts.
