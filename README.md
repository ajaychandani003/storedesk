# StoreDesk

> **Multi-Agent Customer Support System (v0.2)**  
> Built with Strands Agents, Strands Graph, Amazon Bedrock (`apac.amazon.nova-pro-v1:0`), Model Context Protocol (FastMCP), and Python 3.11.

---

## Overview

**StoreDesk** is an autonomous, multi-agent customer support AI system for e-commerce (*Acme Outdoor*). In **v0.2**, StoreDesk uses a **router-and-specialists architecture** built on **Strands Agents**: a central `router` agent delegates requests across focused specialists (`orders_specialist`, `returns_specialist`, `product_specialist`), runs returns through a conditional **Strands Graph** (`returns_graph.py`) validated by a `policy_checker` reflection step, persists conversations via `FileSessionManager`, loads domain skills (`refund-calc`, `brand-voice`), and exports **Strands OpenTelemetry traces & DEBUG logs**.

### Key Capabilities

* **Multi-Agent Router (`app/agents/router.py`)**: Identifies single- and multi-intent customer requests, delegates each sub-task to the right specialist, and synthesizes a clean customer-facing response.
* **Conditional Returns Graph (`app/flows/returns_graph.py`)**: Evaluates eligibility using structured output (`EligibilityResult`) and routes along 3 conditional branches:
  * `ELIGIBLE` -> `create_return_label` (generates mock return label URL + calculates refunds via `calculate_order_refund` / `refund-calc` skill)
  * `NOT_ELIGIBLE` -> `explain_policy` (grounded in `docs/returns-policy.md`)
  * `DAMAGED` -> `escalate_to_human` (7-day reporting rule, photo checklist, conditional fee waiver)
* **Policy Compliance Reflection (`app/agents/returns.py`)**: Runs `policy_checker` on every returns draft before returning it to the router.
* **Session Persistence (`--session`)**: Uses Strands `FileSessionManager` (`sessions/session_<id>/`) so customers can quit mid-conversation and resume where they stopped.
* **Agent Skills (`skills/`)**: Dynamically loads `refund-calc` (deterministic refund math) and `brand-voice` (tone and formatting guidelines).
* **Strands Observability (`app/observability.py`)**: Enables `DEBUG` logging, OpenTelemetry console span export (`StrandsTelemetry`), and `StoreDeskObservabilityHook` tracking agents, tools, model calls, and token usage per turn.
* **Model Context Protocol (`store_mcp/`)**: Decouples database tools (`get_order`, `list_customer_orders`, `search_products`, `check_return_eligibility`) over Streamable-HTTP FastMCP with strict input validation.

---

## Architecture (v0.2)

```mermaid
flowchart TD
    Customer([Customer Input]) --> CLI["Interactive CLI (--session)<br/><code>app/cli.py</code>"]
    CLI --> Obs["Observability & Tracing<br/><code>app/observability.py</code><br/>(Strands DEBUG + OpenTelemetry)"]
    CLI --> Router["Router Agent<br/><code>app/agents/router.py</code><br/>+ FileSessionManager"]

    Router -->|"Order status / history"| Orders["Orders Specialist<br/><code>app/agents/orders.py</code>"]
    Router -->|"Returns / refunds / damage"| Returns["Returns Specialist<br/><code>app/agents/returns.py</code>"]
    Router -->|"Catalogue / pricing / math"| Product["Product Specialist<br/><code>app/agents/product.py</code>"]

    subgraph ReturnsGraph ["Strands Returns Graph (app/flows/returns_graph.py)"]
        Check["check_eligibility<br/>(Structured: ELIGIBLE / NOT_ELIGIBLE / DAMAGED)"]
        Label["create_return_label<br/>(create_mock_return_label + calculate_order_refund)"]
        Policy["explain_policy"]
        Escalate["escalate_to_human"]

        Check -->|"ELIGIBLE"| Label
        Check -->|"NOT_ELIGIBLE"| Policy
        Check -->|"DAMAGED"| Escalate
    end

    Returns --> Check
    Label --> Checker["Policy Checker Reflection<br/><code>run_policy_checker</code>"]
    Policy --> Checker
    Escalate --> Checker
    Checker --> Router

    subgraph MCP_Boundary ["Store-MCP Server (Streamable HTTP :8000)"]
        StoreMCP["FastMCP Server<br/><code>store_mcp/server.py</code>"]
        MCPTools["MCP Tools:<br/>get_order, list_customer_orders,<br/>search_products, check_return_eligibility"]
        StoreMCP --> MCPTools
    end

    Orders <-->|MCP| StoreMCP
    Check <-->|MCP| StoreMCP
    Product <-->|MCP| StoreMCP
    Product --> Calc["Local Tool: calculator"]
    Label --> RefundCalc["Local Tool & Skill:<br/><code>refund-calc</code>"]

    MCPTools <--> DB[(SQLite Database<br/><code>data/store.db</code>)]
    Router --> Response([Customer Response])
```

---

## Project Structure

```text
storedesk/
├── app/
│   ├── agents/
│   │   ├── orders.py           # Orders specialist (get_order, list_customer_orders)
│   │   ├── product.py          # Product specialist (search_products, calculator, brand-voice)
│   │   ├── returns.py          # Returns specialist (runs returns_graph + policy_checker)
│   │   └── router.py           # Central router + FileSessionManager + content-filter retry
│   ├── flows/
│   │   ├── refund_tools.py     # Refund calculator tool wrapping skills/refund-calc/calc.py
│   │   └── returns_graph.py    # Strands Graph (check_eligibility -> 3 conditional branches)
│   ├── agent_mcp.py            # Shared Bedrock model & MCP endpoint configuration
│   ├── cli.py                  # Interactive CLI with --session persistence
│   ├── observability.py        # Strands DEBUG logging, OpenTelemetry & hook metrics
│   └── tools.py                # Core SQLite business logic & eligibility checks
├── data/
│   ├── seed.py                 # Database seed script (20 products, 50 customers, 100 orders)
│   └── store.db                # SQLite relational database
├── docs/
│   ├── architecture.md         # Multi-agent architecture design & rationale
│   ├── faq.md                  # Store FAQ knowledge base
│   ├── returns-policy.md       # Official return, refund, and fee policy
│   ├── shipping-policy.md      # Delivery timelines and shipping costs
│   ├── store-mcp-spec.md       # MCP tool, resource, and prompt contracts
│   └── walkthrough-v0.2.md     # 2-minute screen walkthrough script & demo guide
├── skills/
│   ├── brand-voice/SKILL.md    # Customer communication guidelines
│   └── refund-calc/            # Deterministic refund calculator skill & calc.py
├── store_mcp/
│   ├── http_server.py          # Streamable-HTTP MCP entrypoint (127.0.0.1:8000/mcp)
│   └── server.py               # FastMCP tools, resources, and prompts with validation
├── tests/
│   ├── conversations.md        # 25 scripted multi-agent evaluation cases (T01-T25)
│   ├── run_25_conversations.py # Live 25-conversation runner with trace/token metrics
│   ├── test_returns_graph.py   # Offline Strands Graph branch tests (ELIGIBLE/NOT_ELIGIBLE/DAMAGED)
│   ├── test_session_resume.py  # Offline CLI --session stop & resume test
│   └── ...                     # Additional triage, tool-choice, and policy tests
├── reports/
│   ├── v0.2.md                 # v0.2 evaluation report (25/25 PASS, calls & tokens)
│   └── ...                     # Prior v0.1 & benchmark reports
├── requirements.txt
└── README.md
```

---

## How to Run It

### 1. Prerequisites

* **Python 3.11+**
* **AWS Account** with Amazon Bedrock access (default model: `apac.amazon.nova-pro-v1:0` in `ap-southeast-2`; override via `STORE_DESK_MODEL_ID`)
* AWS credentials configured (`~/.aws/credentials` or environment variables)

### 2. Setup Virtual Environment

```powershell
git clone https://github.com/ajaychandani003/storedesk.git
cd storedesk

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Seed the Database

```powershell
python data/seed.py
```

### 4. Start the Store-MCP Server (Terminal 1)

```powershell
python -m store_mcp.http_server
```
*Listens at `http://127.0.0.1:8000/mcp`.*

### 5. Launch the StoreDesk CLI (Terminal 2)

```powershell
# Stateless chat
python -m app.cli

# Persistent session (quit anytime and resume later with the same --session ID)
python -m app.cli --session customer-101
```

---

## Testing & Evaluation (v0.2)

### Fast Offline Unit Tests (Graph Branches & Session Resume)
```powershell
python -m unittest tests.test_returns_graph tests.test_session_resume -v
```

### Full Live 25-Conversation Suite (MCP + Bedrock + Observability)
```powershell
python -m tests.run_25_conversations
```

### v0.2 Benchmark Summary ([reports/v0.2.md](reports/v0.2.md))
* **Pass Rate:** **25 / 25 PASS** (`T01`–`T25`, covering Orders, all 3 Returns-Graph branches, Product, Complaints, Out-of-Scope, Security, and 5 Multi-Intent queries)
* **Average Model Calls / Conversation:** `5.36` (`134` total)
* **Average Input Tokens / Conversation:** `8,740.7` (`218,517` total)
* **Average Output Tokens / Conversation:** `569.5` (`14,238` total)
* **Average Total Tokens / Conversation:** `9,310.2` (`232,755` total)

---

## License

This project is open-source and available under the MIT License.
