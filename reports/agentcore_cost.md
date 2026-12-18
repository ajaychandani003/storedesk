# StoreDesk Cost per 1,000 Conversations (Bedrock Tokens + AgentCore Usage)

**Date:** 2026-12-18  
**Environment:** Deployed AWS Bedrock AgentCore (`ap-southeast-2`, Runtime `StoreDeskAgentCore_default_agent-CL62DVBVQv` v20)  
**Source Run:** Live authenticated 25-conversation checkpoint suite (`T01`–`T25`, `reports/checkpoint_verification.json`, scaled $\times 40$)  
**Models:** `apac.amazon.nova-pro-v1:0` (Router, Policy Checker) and `apac.amazon.nova-lite-v1:0` (Orders, Product, Returns specialists)

---

## Executive Summary

| Cost Category | Measured (25 conv) | Scaled (1,000 conv) | Cost / 1,000 Conv (USD) | Cost / Conv (USD) | Share |
|---|---:|---:|---:|---:|---:|
| **Bedrock LLM Inference** | `96` calls (`$0.082945`) | `3,840` calls | **$3.3178** | `$0.00332` | 29.4% |
| **Bedrock Guardrail (`gn3ctfl54vpd` v5)** | `345` text units (all hops) | `13,800` text units | **$5.5200** | `$0.00552` | 48.9% |
| **AgentCore Memory (`StoreDeskMemory`)** | `50` LTM retrieves, `23` writes | `2,000` retrieves + `~1,500` records/mo | **$2.1280** | `$0.00213` | 18.8% |
| **AgentCore Runtime (vCPU + RAM)** | `257.79s` wall (`10.31s`/conv) | `2.864` active hrs (+120s idle RAM) | **$0.3241** | `$0.00032` | 2.9% |
| **AgentCore Gateway (`sdesk-gateway`)** | `28` `POST /mcp` calls | `1,120` invocations | **$0.0056** | `$0.00001` | <0.1% |
| **AWS Lambda (`sdesk-tools`)** | `10.89 ms` avg billed (`256 MB`) | `1,120` tool executions | **$0.0003** | `$0.00000` | <0.1% |
| **Total All-In (Current Config)** | | | **$11.2958** | **$0.01130** | **100%** |

- **Total Excluding Guardrails:** **$5.7758 per 1,000 conversations** (`$0.00578` / conversation)
- **With Edge-Only Guardrail Optimization:** **$6.6238 per 1,000 conversations** (`$0.00662` / conversation)

---

## 1. Bedrock Token Metrics (Observed `[Agent End]` Logs)

Pricing rates from `app/agent/app/metrics.py` (USD per 1M tokens):
- **Amazon Nova Pro (`apac.amazon.nova-pro-v1:0`):** `$0.80` input | `$3.20` output | `$0.80` cache-write | `$0.20` cache-read
- **Amazon Nova Lite (`apac.amazon.nova-lite-v1:0`):** `$0.06` input | `$0.24` output | `$0.06` cache-write | `$0.015` cache-read

### Breakdown by Model (25 Conversations → 1,000 Conversations)

| Model | Calls (25) | Uncached Input (25) | Output (25) | Cache Read (25) | Cache Write (25) | Cost (25 Conv) | Cost / 1,000 Conv |
|---|---:|---:|---:|---:|---:|---:|---:|
| `apac.amazon.nova-pro-v1:0` | 49 | 1,262 | 6,659 | 74,861 | 52,616 | `$0.079385` | **$3.1754** |
| `apac.amazon.nova-lite-v1:0` | 47 | 2,870 | 5,247 | 46,696 | 23,788 | `$0.003560` | **$0.1424** |
| **Total LLM Inference** | **96** | **4,132** | **11,906** | **121,557** | **76,404** | **`$0.082945`** | **$3.3178** |

### Breakdown by Agent (25 Conversations)

| Agent | Runs | Model Calls | Cost (25 Conv) | Share of LLM Cost |
|---|---:|---:|---:|---:|
| `router` | 26 | 46 | `$0.073485` | 88.6% |
| `policy_checker` | 3 | 3 | `$0.005900` | 7.1% |
| `create_return_label` | 3 | 7 | `$0.000991` | 1.2% |
| `product_specialist` | 7 | 16 | `$0.000922` | 1.1% |
| `orders_specialist` | 9 | 17 | `$0.000889` | 1.1% |
| `explain_policy` | 5 | 5 | `$0.000499` | 0.6% |
| `escalate_to_human` | 2 | 2 | `$0.000259` | 0.3% |

*(Note: `T18` and `T20` were blocked by Guardrail input filtering before LLM token billing, yielding `$0.00` token usage.)*

---

## 2. AgentCore Infrastructure & Guardrail Usage

### A. Bedrock Guardrail (`gn3ctfl54vpd`, Version `5`)
- **Active paid filters:** Content Filters (`$0.15/1k` text units) + Denied Topics (`$0.15/1k` text units) + Sensitive Information/PII (`$0.10/1k` text units) = **`$0.40 per 1,000 text units`** (word filters & regexes have no extra charge).
- **Observed scan volume (all hops):** `create_bedrock_model()` attaches `guardrailConfig` to every `BedrockModel`, scanning all `96` `ConverseStream` cycles (`246` input text units + `99` output text units = `345` text units across 25 conversations → `13,800` text units per 1,000).
- **Cost per 1,000 conversations:** `13.8 * $0.40 =` **$5.5200**.

### B. AgentCore Runtime (`StoreDeskAgentCore_default_agent`)
- **Observed execution timing:** `257.79s` server wall duration across 25 conversations (`10.31s` avg/conversation → `2.8643` hours per 1,000).
- **I/O Wait vs Active CPU:** Bedrock `chat` waits summed to `252.88s` and Gateway HTTP MCP waits summed to `7.37s`. Since AgentCore Runtime pauses vCPU billing during I/O wait, active Python CPU is ~5% (`~0.1432` vCPU-hrs per 1,000 conversations).
- **Rates (Runtime v2 Arm consumption estimate):** `~$0.1276 / vCPU-hr` and `~$0.0169 / GB-hr` (with `~0.5 GB` microVM RAM footprint).
  - Active CPU: `0.1432 * $0.1276 =` **$0.0183**
  - Active memory only (`2.8643 hr * 0.5 GB * $0.0169`): `$0.0242` (Subtotal active-only: `$0.0425`)
  - Memory including 120s Runtime v2 idle-reclamation window per unique session (`18.10 GB-hrs * $0.0169`): **`$0.3059`**
- **Cost per 1,000 conversations (with 120s idle RAM):** **`$0.3241`** (`$0.0425`–`$0.3241`).

### C. AgentCore Memory (`StoreDeskMemory`)
- **Observed operations (25 conv → 1,000 conv):**
  - `list_events`: `25` → `1,000`
  - `create_event`: `23` → `920` (`~0.64 MB` ingested + `~1.5 MB` retrieved per 1,000 conv → **`~$0.0030`** STM)
  - `retrieve_memories` (long-term preferences & summaries): `50` (`2`/conv) → `2,000` retrievals @ `$0.50 / 1,000` = **`$1.0000`**
- **Long-term record storage (estimated `~1.5` extracted records/conv = `1,500` records/month @ `$0.75 / 1,000` records/month):** **`$1.1250`** *(recurring monthly for retained 30-day records)*.
- **Cost per 1,000 conversations:** **$2.1280**.

### D. AgentCore Gateway (`sdesk-gateway-afgjdo2nhz`) & AWS Lambda (`sdesk-tools`)
- **Observed Gateway tool calls:** `28` `POST /mcp` (`tools/call`) spans across 25 conversations (`1.12` calls/conv → `1,120` invocations per 1,000) @ `$0.005 / 1,000` invocations = **`$0.0056`**.
- **Observed Lambda (`sdesk-tools`):** `256 MB` allocated (`34 MB` peak used), `10.89 ms` average billed duration → **`~$0.0003`** per 1,000 invocations.

---

## 3. Cost Optimization Opportunity

| Optimization | Guardrail Cost / 1k | Total Cost / 1k | Savings vs Current |
|---|---:|---:|---:|
| **Current (Guardrail on all 96 internal LLM calls)** | `$5.5200` | **$11.2958** | — |
| **Apply Guardrail only at customer boundary (`53` units/25 conv)** | `$0.8480` | **$6.6238** | **-$4.6720 (-41.4%)** |

*(Scope note: Figures exclude CloudWatch log ingestion/retention, Amazon Cognito MAU billing, and optional staff-only Code Interpreter sessions not executed in the 25-conversation customer benchmark.)*
