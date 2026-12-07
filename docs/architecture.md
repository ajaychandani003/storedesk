# StoreDesk – Architecture Design

## 1. Overview

StoreDesk is an AI-powered customer support assistant for an ecommerce store. It uses Amazon Bedrock, Strands Agents, and MCP tools to answer customer questions using store data and business policies.

The target architecture uses a **router-based multi-agent design**. A central router identifies the request type and directs it to the appropriate specialist agent. Each specialist uses only the tools and knowledge required for its responsibility.

The design prioritizes:
- Accurate and predictable responses.
- Clear separation of responsibilities.
- Reuse of existing MCP tools.
- Controlled tool access.
- Maintainability and extensibility.
- Lower latency and cost for simple requests.

## 2. Request Types and Pattern Selection

### 2.1 Order Status – Workflow

**Selected pattern: Workflow**

Order status requests follow a predictable sequence: identify the order, retrieve its details, and communicate the current status to the customer. A deterministic workflow is suitable because the steps are known in advance and do not require complex autonomous reasoning.

**Tools:**
- `get_order`
- `list_customer_orders`

### 2.2 Returns and Refunds – Workflow

**Selected pattern: Workflow**

Return requests require checking order details, delivery information, and return eligibility against store policies. A controlled workflow helps ensure that eligibility is checked before communicating the next steps, while avoiding unauthorized refunds or cancellations.

**Tools:**
- `get_order`
- `check_return_eligibility`

**Reflection:** Apply a reviewer step before sending responses involving return decisions or refund commitments. The reviewer checks that the response follows the return policy and does not promise an unauthorized action.

### 2.3 Product Questions – Single Agent

**Selected pattern: Single Agent**

Product questions can be handled by one focused agent that understands the customer's request and searches the product catalogue when necessary. This is sufficient for product discovery, pricing, and basic product information without introducing additional agents and orchestration overhead.

**Tools:**
- `search_products`
- `calculator` when a calculation is required.

### 2.4 Complaints – Orchestrator

**Selected pattern: Orchestrator**

Complaints can involve multiple responsibilities, such as retrieving order details, checking return eligibility, and understanding store policies. An orchestrator coordinates the relevant capabilities and combines their results into one helpful response.

**Tools:**
- `get_order`
- `check_return_eligibility`
- `list_customer_orders` when customer order history is relevant.

**Reflection:** Apply an evaluator–optimizer step before sending the final response. It checks empathy, factual accuracy, policy compliance, and whether the response addresses the customer's actual complaint.

### 2.5 Staff Questions – Single Agent

**Selected pattern: Single Agent**

Staff questions can initially be handled by a dedicated internal knowledge agent that answers questions using approved company documentation and operational policies. A single agent is sufficient for knowledge lookup and explanation; it should only access internal resources that the employee is authorized to use.

**Proposed future capabilities:**
- Internal knowledge-base search.
- Staff documentation and SOP retrieval.
- Role-based access control.

These capabilities require additional internal knowledge resources and tools; they are not part of the current StoreDesk MCP implementation.

## 3. Target Architecture

The target design separates request classification, specialist responsibilities, tool access, and response validation.

```mermaid
flowchart TD
    U["Customer / Staff Request"] --> R["Request Router"]

    R -->|"Order status"| O["Order Status Specialist"]
    R -->|"Returns / Refunds"| RET["Returns Specialist"]
    R -->|"Product questions"| P["Product Specialist"]
    R -->|"Complaints"| C["Complaint Orchestrator"]
    R -->|"Staff questions"| S["Staff Knowledge Agent"]

    O --> OT["Order MCP Tools"]
    RET --> RT["Order + Return MCP Tools"]
    P --> PT["Product Search + Calculator"]
    C --> CT["Order + Return + Policy Tools"]
    S --> ST["Internal Knowledge Base"]

    OT --> D[("Store Database")]
    RT --> D
    PT --> D
    CT --> D
    ST --> KB[("Internal Documents")]

    RET --> RR["Reflection / Policy Reviewer"]
    C --> CR["Reflection / Response Reviewer"]

    RR --> OUT["Final Response"]
    CR --> OUT
    O --> OUT
    P --> OUT
    S --> OUT
```

### Architecture Components

**1. Request Router**

Identifies the intent of the incoming request and routes it to the appropriate specialist. It should avoid unnecessary tool calls and should ask for clarification when the request cannot be classified confidently.

**2. Specialist Agents**

Each specialist has a focused system prompt, defined responsibilities, and access to the tools required for its task.

**3. MCP Tool Layer**

Provides a standardized interface between agents and business capabilities. Existing MCP tools retrieve order information, list customer orders, search products, and check return eligibility.

**4. Data Layer**

The StoreDesk database provides product, customer, order, and related business information. Internal documents will support the future staff knowledge agent.

**5. Reflection Layer**

A separate evaluator reviews selected high-impact responses before they are sent. It checks policy compliance, accuracy, completeness, and tone. Reflection is applied selectively rather than to every request to control latency and model costs.

## 4. Reflection Strategy

Reflection should be used where incorrect responses could create customer dissatisfaction or business risk.

| Request Type | Reflection | Reason |
|---|---|---|
| Order status | Not required by default | Data comes directly from the order tool |
| Returns and refunds | Yes | Verify return policy and avoid unauthorized promises |
| Product questions | Not required by default | Catalogue results provide the source information |
| Complaints | Yes | Check empathy, accuracy, and policy compliance |
| Staff questions | Not required by default | Answers should be grounded in approved internal documentation |

The reviewer should not invent missing information or override the source tool results. If important information is unavailable, the agent should communicate that limitation.

## 5. Rejected Alternative

### One General-Purpose Agent for Every Request

A single general-purpose agent with access to every tool was considered but rejected as the target architecture.

Although this design is simpler initially, it can become difficult to manage as the number of tools and request types increases. The agent may select irrelevant tools, mix unrelated responsibilities, or require a large and complicated system prompt.

A multi-agent design introduces some additional orchestration cost, but provides clearer responsibilities, more controlled tool access, and better maintainability.

A fully autonomous orchestrator for every request was also avoided because simple order-status and product questions do not need complex multi-agent reasoning. It would add unnecessary latency, model usage, and unpredictability.

## 6. Implementation Roadmap

The architecture can be introduced incrementally:

1. Keep the existing StoreDesk MCP server and tools.
2. Implement request classification and routing.
3. Introduce focused order-status, returns, and product specialists.
4. Add complaint orchestration and response reflection.
5. Build the internal knowledge base and staff specialist.
6. Add evaluation tests for routing accuracy, tool selection, policy compliance, and final response quality.

## 7. Conclusion

StoreDesk will use a router-based architecture with focused specialist agents and deterministic workflows for predictable business operations.

Reflection will be reserved for higher-risk responses, particularly returns, refunds, and complaints. This balances reliability and maintainability against latency, complexity, and model costs.
