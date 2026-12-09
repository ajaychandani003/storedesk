# StoreDesk – Architecture Design (v0.2)

## 1. Overview

StoreDesk is an AI-powered customer support assistant for an ecommerce store (*Acme Outdoor*). It uses **Amazon Bedrock**, **Strands Agents**, **Strands Graph**, **AgentSkills**, and **MCP tools** to answer customer questions using store data and business policies.

The v0.2 architecture implements a **router-based multi-agent design**. A central `router` agent identifies single- and multi-intent requests and delegates each intent to the appropriate specialist agent. Each specialist accesses only the tools, skills, and documents required for its responsibility.

The design prioritizes:
- Accurate and predictable responses.
- Clear separation of responsibilities.
- Deterministic branching for return workflows via Strands Graph.
- Reuse of existing Store-MCP tools with strict boundary validation.
- Controlled tool access and policy reflection on high-risk actions.
- End-to-end observability (Strands `DEBUG` logs, OpenTelemetry traces, model calls, and token usage).
- Persistent multi-turn sessions via `FileSessionManager`.

---

## 2. Request Types and Pattern Selection

### 2.1 Order Status & History – Specialist Agent (`orders_specialist`)

**Selected pattern: Focused Tool-Calling Specialist**

Order status, item breakdown, delivery-date, and order-history inquiries follow a direct lookup pattern. `orders_specialist` (`app/agents/orders.py`) is restricted to read-only order MCP tools and instructed not to expose unnecessary customer PII.

**Tools:**
- `get_order` (MCP)
- `list_customer_orders` (MCP)

### 2.2 Returns, Refunds & Damaged Items – Strands Graph + Reflection (`returns_specialist`)

**Selected pattern: Conditional Strands Graph + Policy Checker Reflection**

Return requests carry business and financial risk. Instead of free-form reasoning, `returns_specialist` (`app/agents/returns.py`) always executes a deterministic **Strands Graph** (`app/flows/returns_graph.py`) followed by a `policy_checker` reflection pass:

1. **`check_eligibility`**: Uses structured output (`EligibilityResult`: `ELIGIBLE | NOT_ELIGIBLE | DAMAGED`) and handles negations (e.g., `"not damaged"`). Calls `check_return_eligibility` (MCP) when an order ID is supplied without affirmative damage.
2. **Conditional Edges from `check_eligibility`**:
   - **`ELIGIBLE` -> `create_return_label`**: Generates a mock return label URL (`create_mock_return_label`) and, when refund amounts are requested, invokes `calculate_order_refund` (`skills/refund-calc/calc.py`).
   - **`NOT_ELIGIBLE` -> `explain_policy`**: Explains the tool's ineligibility reason, answers general policy questions from `docs/returns-policy.md`, or asks for a missing order number.
   - **`DAMAGED` -> `escalate_to_human`**: Escalates damaged, defective, or wrong-item claims for human support review, states the 7-day reporting window and conditional $5 fee waiver, and requests photos without re-asking for already-provided details.
3. **Reflection (`policy_checker`)**: Reviews every graph draft against `docs/returns-policy.md` and the verified `EligibilityResult` before returning it to the router.

**Tools & Skills:**
- `check_return_eligibility` (MCP)
- `create_mock_return_label` (Local tool)
- `calculate_order_refund` (Local tool backed by `skills/refund-calc/calc.py`)
- `refund-calc` & `brand-voice` (`AgentSkills`)

### 2.3 Product Questions – Specialist Agent (`product_specialist`)

**Selected pattern: Focused Tool-Calling Specialist**

Product discovery, category filtering, price comparisons, and discount arithmetic are handled by `product_specialist` (`app/agents/product.py`) using `search_products` (with category vs. keyword rules), `calculator`, and the `brand-voice` skill.

**Tools & Skills:**
- `search_products` (MCP)
- `calculator` (Strands community tool)
- `brand-voice` (`AgentSkills`)

### 2.4 Multi-Intent, Complaints, Out-of-Scope & Security – Central Router (`router`)

**Selected pattern: Router / Orchestrator with Session Persistence**

`router` (`app/agents/router.py`) handles:
- **Multi-intent requests**: Calls multiple specialists once per intent and combines their outputs into clearly organized sections.
- **General complaints & out-of-scope / security requests**: Responds empathetically or refuses unauthorized database/off-topic requests directly without unnecessary specialist or MCP calls.
- **Session resumption**: Uses `FileSessionManager` (`sessions/session_<id>/`) so CLI sessions (`app/cli.py --session <id>`) persist across quits and restarts, passing earlier-turn context into follow-up specialist calls.

---

## 3. Implemented Architecture (v0.2)

```mermaid
flowchart TD
    U["Customer Input<br/><code>app/cli.py --session</code>"] --> R["Router Agent<br/><code>app/agents/router.py</code>"]
    SM[("FileSessionManager<br/><code>sessions/</code>")] <--> R
    OBS["Observability Layer<br/><code>app/observability.py</code><br/>(Strands DEBUG + OpenTelemetry + Hook)"] -.->|"Traces & Metrics"| R

    R -->|"Order status / history"| O["orders_specialist<br/><code>app/agents/orders.py</code>"]
    R -->|"Returns / refunds / damage"| RET["returns_specialist<br/><code>app/agents/returns.py</code>"]
    R -->|"Catalogue / pricing / math"| P["product_specialist<br/><code>app/agents/product.py</code>"]
    R -->|"Out-of-scope / prompt injection / empathy"| OUT["Final Customer Response"]

    subgraph RG ["Strands Returns Graph (app/flows/returns_graph.py)"]
        CE["check_eligibility<br/>(Structured EligibilityResult)"]
        CRL["create_return_label<br/>(mock label URL + refund-calc)"]
        EP["explain_policy<br/>(docs/returns-policy.md)"]
        EH["escalate_to_human<br/>(7-day window + photo checklist)"]

        CE -->|"ELIGIBLE"| CRL
        CE -->|"NOT_ELIGIBLE"| EP
        CE -->|"DAMAGED"| EH
    end

    RET --> CE
    CRL --> PC["policy_checker<br/>(Reflection Gate)"]
    EP --> PC
    EH --> PC
    PC --> R

    O --> OT["MCP: get_order, list_customer_orders"]
    CE --> RT["MCP: check_return_eligibility"]
    P --> PT["MCP: search_products + calculator"]
    CRL --> LT["Local: create_mock_return_label,<br/>calculate_order_refund"]

    OT --> D[("SQLite Database<br/><code>data/store.db</code>")]
    RT --> D
    PT --> D
    LT --> D

    O --> R
    P --> R
    R --> OUT
```

### Architecture Components

1. **CLI & Session Layer (`app/cli.py`, `FileSessionManager`)**: Interactive terminal interface accepting `--session <id>` to persist and resume multi-turn conversations on disk.
2. **Router Agent (`app/agents/router.py`)**: Central Amazon Nova Pro orchestrator (`apac.amazon.nova-pro-v1:0`) with single-call specialist batching, `<thinking>` tag stripping, and stateless content-filter recovery.
3. **Specialist Agents (`app/agents/`)**: Focused Strands `Agent`s with least-privilege tool allowlists and `AgentSkills` (`refund-calc`, `brand-voice`).
4. **Returns Graph (`app/flows/returns_graph.py`)**: Four-node Strands `GraphBuilder` workflow (`check_eligibility`, `create_return_label`, `explain_policy`, `escalate_to_human`) driven by structured Pydantic state.
5. **Policy Checker Reflection (`app/agents/returns.py`)**: Reviews every returns-graph output against `docs/returns-policy.md` and the verified eligibility JSON before releasing the response.
6. **Observability (`app/observability.py`)**: Configures Strands `DEBUG` logging, OpenTelemetry console span export (`StrandsTelemetry`), and `StoreDeskObservabilityHook` to record agents, tools, model calls, and token counts (`reports/v0.2.md`).
7. **MCP Tool Layer (`store_mcp/`)**: FastMCP Streamable-HTTP server (`127.0.0.1:8000/mcp`) enforcing regex and type validation in front of `data/store.db`.

---

## 4. Reflection Strategy

Reflection (`policy_checker`) is applied selectively to returns and refund flows where policy mistakes create financial or customer-trust risk:

| Request Type | Reflection | Reason |
|---|---|---|
| Order status | Not required | Facts come directly from `get_order` / `list_customer_orders` |
| Returns, refunds & damage | **Yes (`policy_checker`)** | Verifies 30-day window, final-sale rules, $5 fee waiver, 7-day damage rule, and prevents unauthorized approval claims |
| Product questions | Not required | Grounded in `search_products` and deterministic `calculator` |
| Out-of-scope / security | Handled by router guardrails | Refused directly without calling database tools |

---

## 5. Rejected Alternative

### One General-Purpose Agent for Every Request

A single general-purpose agent with access to every tool was evaluated in v0.1 and replaced by the v0.2 multi-agent design.

Although a single agent uses fewer hops on trivial queries, mixing order lookup, return eligibility, refund math, product search, and policy enforcement in one prompt increases tool-selection errors and makes policy compliance harder to enforce. Separating routing, deterministic graph branching (`returns_graph.py`), and `policy_checker` reflection gives predictable routing (verified at **25/25 PASS** in `reports/v0.2.md`) while keeping simple order/product queries fast (`1–4` model calls).

---

## 6. Future Roadmap

- **Staff Knowledge Agent**: Internal knowledge-base retrieval with role-based access control for store staff SOPs (not part of the current customer-facing MCP server).
- **Shipping Policy Tool / Specialist**: Expose `docs/shipping-policy.md` as an explicit specialist or resource-backed tool for shipping cost and transit inquiries.
