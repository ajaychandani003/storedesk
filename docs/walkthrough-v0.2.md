# StoreDesk v0.2 — 2-Minute Screen Walkthrough Script

Use this script to record a crisp 2-minute walkthrough covering architecture, live returns-graph routing, session resumption, Strands observability, and v0.2 evaluation results.

## Pre-Recording Setup (Before Starting Screen Capture)

1. Open two PowerShell terminals in `d:\MyWork\Projects\Learning\AgenticAI\storedesk` with `.\venv\Scripts\Activate.ps1`.
2. In **Terminal 1**, start the MCP server:
   ```powershell
   python -m store_mcp.http_server
   ```
3. Have `README.md` (Mermaid diagram) and `reports/v0.2.md` open in VS Code / Antigravity tabs.

---

## Timed Recording Script (2:00 Total)

### 0:00 – 0:25 | Architecture Overview (`README.md` / `docs/architecture.md`)
- Show the `README.md` Mermaid diagram.
- **Narration:** *"StoreDesk v0.2 moves from a single loop to a Strands multi-agent router architecture. A central `router` with `FileSessionManager` delegates to `orders_specialist`, `product_specialist`, and `returns_specialist`. All return requests execute a deterministic 4-node Strands Graph (`check_eligibility` -> `create_return_label`, `explain_policy`, or `escalate_to_human`), reviewed by `policy_checker` and instrumented with Strands OpenTelemetry tracing and DEBUG logs."*

### 0:25 – 1:10 | Live Session Resume & Eligible Returns Graph (`Terminal 2`)
- Start a persisted CLI session without an order number:
  ```powershell
  python -m app.cli --session demo-v02
  ```
- Type:
  ```text
  I want to return an item. The product is not damaged.
  ```
- Point out `explain_policy` asking for the order number in the trace, then type `quit`.
- Resume the exact same session:
  ```powershell
  python -m app.cli --session demo-v02
  ```
- Type:
  ```text
  Order 87 — and how much refund would I get for all items?
  ```
- Point out in the Strands logs/traces:
  - `FileSessionManager` restoring earlier messages.
  - `check_eligibility` -> `check_return_eligibility` -> `ELIGIBLE` -> `create_return_label`.
  - `create_mock_return_label` returning `return-87.pdf` + `calculate_order_refund` (`$464.96` after `$5.00` fee).
  - `policy_checker` passing the draft.
- Type `quit`.

### 1:10 – 1:35 | Multi-Intent & Observability Demo (`Terminal 2`)
- Run a quick stateless multi-intent query (or show `tests/test_returns_graph.py` passing):
  ```powershell
  python -m unittest tests.test_returns_graph tests.test_session_resume -v
  ```
- **Narration:** *"Our offline suite verifies all 3 graph branches (`ELIGIBLE`, `NOT_ELIGIBLE`, `DAMAGED`) plus CLI `--session` persistence in under a second."*

### 1:35 – 2:00 | Live 25-Conversation Benchmark (`reports/v0.2.md`)
- Switch to `reports/v0.2.md` in the editor.
- Highlight:
  - **25 / 25 PASS** across Orders, all 3 Returns-Graph branches, Product, Complaints, Out-of-Scope, Security, and 5 Multi-Intent messages.
  - **Average Model Calls:** `5.36` per conversation.
  - **Average Total Tokens:** `9,310.2` per conversation.
- **Closing:** *"That's StoreDesk v0.2 — observed, tested, and tagged."*
