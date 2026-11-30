# StoreDesk

> **Production-Grade Agentic AI Customer Support System**  
> Built with AWS Bedrock, Model Context Protocol (FastMCP), and Python 3.11.

---

## Overview

**StoreDesk** is an autonomous, production-oriented customer support AI agent designed for e-commerce (modeled around *Acme Outdoor*). Unlike basic chatbots that rely purely on text generation, StoreDesk implements an **agentic two-stage architecture**: it first validates and triages incoming customer messages using structured outputs, and then executes a multi-turn tool-calling loop connected via **Model Context Protocol (MCP)** to query order statuses, check return policies, and search the product catalog against a live database.

### Key Capabilities

* **Deterministic Triage & Safety**: Evaluates customer messages with structured Pydantic extraction to detect intent (`order_status`, `return`, `product_question`, `complaint`, `other`), urgency, sentiment, and order IDs before invoking the core agent.
* **Strict Policy Enforcement**: Validates return eligibility programmatically based on delivery dates (30-day window), item final-sale flags, and damage exception rules.
* **Model Context Protocol (MCP)**: Implements tools, resources, and prompt templates over a standardized Streamable-HTTP FastMCP server, completely decoupling tool implementations from the LLM client.
* **Prompt Injection Resilience**: Built-in defenses against malicious instruction overrides, prompt leak requests, and off-topic diversions.
* **Response Sanitization**: Strips internal reasoning `<thinking>` tags and prevents raw database or execution errors from ever leaking to customers.

---

## Architecture

StoreDesk employs a layered pipeline that processes customer requests through validation, planning, tool execution, and response synthesis:

```mermaid
flowchart TD
    Customer([Customer Input]) --> CLI["Interactive CLI<br/><code>app/cli.py</code>"]
    CLI --> Triage["Structured Triage Layer<br/><code>app/triage.py</code><br/>(Pydantic + Bedrock)"]
    
    Triage -->|Intent, Urgency, Order ID| AgentLoop["Agent Loop<br/><code>app/agent_loop.py</code><br/>(Bedrock Converse API)"]
    
    subgraph MCP_Boundary ["MCP Server Layer (Streamable HTTP)"]
        StoreMCP["Store MCP Server<br/><code>store_mcp/server.py</code><br/><code>store_mcp/http_server.py</code>"]
        
        Tools["MCP Tools:<br/>• get_order<br/>• list_customer_orders<br/>• search_products<br/>• check_return_eligibility"]
        Resources["MCP Resources:<br/>• returns-policy.md<br/>• shipping-policy.md<br/>• faq.md"]
        Prompts["MCP Prompts:<br/>• draft_apology"]
        
        StoreMCP --> Tools
        StoreMCP --> Resources
        StoreMCP --> Prompts
    end

    AgentLoop <-->|JSON-RPC via Streamable-HTTP| StoreMCP
    Tools <-->|SQL Queries & Validation| DB[(SQLite Database<br/><code>data/store.db</code>)]
    
    AgentLoop --> Cleaner["Response Cleaner<br/>(Filter reasoning / thinking tags)"]
    Cleaner --> CLI
    CLI --> Response([Customer Response])
```

### Architectural Flow: `CLI → Triage → Agent Loop → Store-MCP → SQLite`

1. **CLI (`app/cli.py`)**: Provides the interactive conversational loop for customer queries.
2. **Triage (`app/triage.py`)**:
   - Classifies customer intent, extracts explicit order identifiers, and scores urgency and sentiment using a Pydantic schema (`Triage`).
   - Serves as the first line of defense against prompt injection by separating untrusted customer input from initial decision-making.
3. **Agent Loop (`app/agent_loop.py`)**:
   - Manages multi-turn conversation with AWS Bedrock using the Converse API.
   - Discovers MCP tools dynamically and converts MCP schemas into Bedrock tool specifications.
   - Handles model tool requests, invokes the MCP endpoints, feeds results back to the model, and terminates when a final response is generated (bounded by `MAX_ITERATIONS`).
4. **Store-MCP Server (`store_mcp/server.py` & `store_mcp/http_server.py`)**:
   - Exposes tools over Streamable-HTTP (`http://127.0.0.1:8000/mcp`) via FastMCP.
   - Enforces strict input validation (regex checks on order IDs, email formats, and string lengths).
5. **SQLite Database (`data/store.db`)**:
   - Relational store with foreign keys, storing customers, orders (with JSON item records), and product records with `final_sale` flags.

---

## Project Structure

```text
storedesk/
├── app/
│   ├── agent_loop.py       # Bedrock Converse tool loop & MCP client
│   ├── cli.py              # Interactive customer support CLI application
│   ├── compare.py          # Prompt variant benchmark & evaluation tool
│   ├── tools.py            # Core business logic & database query operations
│   └── triage.py           # Structured classification & entity extraction
├── data/
│   ├── seed.py             # Database generation script (customers, products, orders)
│   └── store.db            # SQLite relational database
├── docs/
│   ├── faq.md              # Store FAQ knowledge base
│   ├── returns-policy.md   # Return, refund, and fee policies
│   ├── shipping-policy.md  # Delivery timelines and shipping costs
│   └── store-mcp-spec.md   # Specification of MCP tools and contracts
├── prompts/
│   ├── system.md           # Production system prompt with safety rules
│   ├── system_v1.txt       # Baseline prompt variant
│   ├── system_v2.txt       # Structured policy prompt variant
│   └── system_v3.txt       # Strict defense & concise prompt variant
├── reports/
│   └── prompt-compare.md   # Benchmark analysis across prompt variants
├── store_mcp/
│   ├── http_server.py      # HTTP server entrypoint for MCP
│   └── server.py           # FastMCP server definition (tools, resources, prompts)
├── tests/
│   ├── test_triage.py      # Test runner for triage accuracy and edge cases
│   ├── tickets.jsonl       # Sample customer service tickets
│   └── triage_cases.jsonl  # Golden dataset for triage classification tests
├── requirements.txt        # Python package dependencies
└── README.md
```

---

## How to Run It

### 1. Prerequisites

* **Python 3.11+** installed.
* **AWS Account** with access to Amazon Bedrock (e.g. `apac.amazon.nova-pro-v1:0` or Anthropic Claude models in `ap-south-1` or your preferred region).
* AWS credentials configured via AWS CLI (`~/.aws/credentials`) or environment variables:
  ```bash
  export AWS_ACCESS_KEY_ID="your-access-key"
  export AWS_SECRET_ACCESS_KEY="your-secret-key"
  export AWS_REGION="ap-south-1"
  ```

### 2. Setup Virtual Environment

```bash
# Clone the repository
git clone https://github.com/ajaychandani003/storedesk.git
cd storedesk

# Create Python virtual environment
python -m venv venv

# Activate virtual environment
# On Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# On macOS / Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Seed the Database

Generate the sample SQLite database with products, customers, and orders:

```bash
python data/seed.py
```
*Creates `data/store.db` with 20 products, 50 customers, and 100 realistic orders spanning various statuses (`placed`, `shipped`, `delivered`, `returned`).*

### 4. Start the Store-MCP Server

Start the FastMCP HTTP server in a dedicated terminal:

```bash
python store_mcp/http_server.py
```
*The MCP server will listen at `http://127.0.0.1:8000/mcp`.*

### 5. Launch the StoreDesk CLI

In another terminal (with the virtualenv activated):

```bash
python app/cli.py
```

Now you can interact directly with the agent:
```text
============================================================
       StoreDesk AI Customer Support
============================================================

Type 'exit' or 'quit' to stop.

Customer: I ordered a jacket under order 12, can I return it?
```

### 6. Running Tests & Benchmarks

To run the automated triage evaluation against the golden test suite:
```bash
python tests/test_triage.py
```

To compare prompt versions (`v1`, `v2`, `v3`) on sample tickets:
```bash
python app/compare.py
```

---

## What I Learned

Building StoreDesk provided key real-world lessons in designing production-ready Agentic AI systems:

1. **Two-Stage Triage Beats Single-Step Prompts**:
   Passing raw user input directly to a heavy tool-calling agent is prone to hallucinations, prompt injections, and unnecessary tool calls. Extracting structured metadata (`intent`, `order_id`, `sentiment`) using Pydantic beforehand establishes guardrails and gives the agent clear routing hints while keeping execution safe.

2. **Model Context Protocol (MCP) Standardizes Tooling**:
   Decoupling tools into an independent MCP server over `streamable-http` completely separates business logic and database access from model orchestrations. The client remains generic, automatically discovering tool schemas without hardcoding function dispatchers in the core LLM loop.

3. **Defensive Validation Must Exist at the Tool Boundary**:
   LLMs can pass malformed arguments or be coerced into sending malicious inputs. In `store_mcp/server.py`, every input (order IDs, emails, queries) is strictly validated and normalized with regexes and boundary checks before reaching the SQLite database.

4. **Programmatic Logic for Business Rules**:
   Never rely solely on an LLM to calculate dates or assess return policies from memory. Having dedicated deterministic tools like `check_return_eligibility` calculate calendar differences (e.g. 30-day window) and check database flags (`final_sale`) guarantees 100% compliance with store policies.

5. **Guardrails Against Prompt Injection**:
   Attackers often attempt to hijack support agents to reveal system prompts, customer records, or credentials. Combining an injection-resistant triage prompt, strict tool schemas, and response sanitization ensures the agent stays firmly on topic.

6. **Customer-Facing Output Sanitization**:
   Reasoning models frequently output internal `<thinking>` tags or scratchpads. Implementing a post-processing filter (`clean_customer_response`) guarantees clean, polite, and brand-safe messages delivered to end customers.

---

## License

This project is open-source and available under the MIT License.
