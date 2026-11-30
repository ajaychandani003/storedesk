# StoreDesk MCP Specification

**Status:** Draft  
**Purpose:** Define the input and output contracts for StoreDesk customer-support tools, resources, and prompts before exposing them through an MCP server.

**Implementation note:** `get_order`, `list_customer_orders`, and `check_return_eligibility` reflect the existing StoreDesk tool behavior discussed during development. `search_products` is a proposed contract because its implementation has not yet been defined. Verify it against the actual Python function before wiring it into MCP.

---

# Part 1: MCP Tools

## 1. `get_order`

**Description:** Retrieve the details of a specific order using its order ID.

### Input fields

| Field | Type | Required | Description |
|---|---|---|---|
| `order_id` | `string` | Yes | Unique identifier of the order. |

Example:

```json
{"order_id": "42"}
```

### Output fields

Returns an order object when found, or `null` when no matching order exists.

| Field | Type | Description |
|---|---|---|
| `id` | `integer` or `string` | Order identifier. |
| `status` | `string` | Order status, such as `placed`, `shipped`, `delivered`, or `returned`. |
| `created_at` | `string` | Order creation timestamp. |
| `delivered_at` | `string` or `null` | Delivery timestamp, when available. |
| `customer_name` | `string` | Customer name associated with the order. |
| `customer_email` | `string` | Customer email associated with the order. |
| `items` | `array` | Products included in the order. |
| `items[].product_id` | `integer` | Product identifier. |
| `items[].name` | `string` | Product name. |
| `items[].quantity` | `integer` | Quantity ordered. |
| `items[].unit_price` | `number` | Unit price. |
| `items[].final_sale` | `boolean` or `null` | Final-sale status, if included by the implementation. |

### Possible errors and exceptional outcomes

- `null`: Order not found; this is a normal outcome, not necessarily an execution error.
- `invalid_order_id`: Missing or malformed order ID.
- `database_error`: Database query failed.
- `database_unavailable`: SQLite database cannot be opened.

---

## 2. `list_customer_orders`

**Description:** Retrieve all orders associated with a customer's registered email address.

### Input fields

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | `string` | Yes | Customer email address used to find matching orders. |

Example:

```json
{"email": "customer13@example.com"}
```

### Output fields

Returns an array of order objects. An empty array means no matching orders were found.

| Field | Type | Description |
|---|---|---|
| `id` | `integer` or `string` | Order identifier. |
| `status` | `string` | Order status. |
| `created_at` | `string` | Order creation timestamp. |
| `delivered_at` | `string` or `null` | Delivery timestamp, if returned by the implementation. |
| `customer_name` | `string` | Customer name. |
| `customer_email` | `string` | Customer email. |
| `items` | `array` | Products included in the order. |
| `items[].product_id` | `integer` | Product identifier. |
| `items[].name` | `string` | Product name. |
| `items[].quantity` | `integer` | Quantity ordered. |
| `items[].unit_price` | `number` | Unit price. |

### Possible errors and exceptional outcomes

- Empty array: No orders found for the email; normal empty result.
- `invalid_email`: Missing or invalid email input.
- `database_error`: Database query failed.
- `database_unavailable`: SQLite database cannot be opened.

**Security note:** An email address alone does not prove customer identity. A production application should authenticate or verify the customer before exposing order history.

---

## 3. `search_products`

**Description:** Search the product catalogue by text and return matching product details.

**Status:** Proposed contract; align it with the actual implementation before use.

### Input fields

| Field | Type | Required | Description |
|---|---|---|---|
| `query` | `string` | Yes | Product name, keyword, or phrase. |
| `limit` | `integer` | No | Maximum results. Proposed default: `10`; proposed maximum: `50`. |
| `category` | `string` or `null` | No | Optional category filter. |

Example:

```json
{"query": "yoga mat", "limit": 10, "category": null}
```

### Output fields

Returns an array of matching product objects. An empty array means no products matched.

| Field | Type | Description |
|---|---|---|
| `id` | `integer` | Product identifier. |
| `name` | `string` | Product name. |
| `category` | `string` | Product category. |
| `price` | `number` | Product price. |
| `final_sale` | `boolean` | Whether the product is final sale. |

### Possible errors and exceptional outcomes

- Empty array: No products matched; normal empty result.
- `invalid_query`: Query is missing, empty, or too long.
- `invalid_limit`: Limit is not a positive integer or exceeds the configured maximum.
- `database_error`: Product search query failed.
- `database_unavailable`: SQLite database cannot be opened.

---

## 4. `check_return_eligibility`

**Description:** Check whether an order meets the 30-calendar-day return window and final-sale restrictions.

### Input fields

| Field | Type | Required | Description |
|---|---|---|---|
| `order_id` | `string` | Yes | Unique identifier of the order to check. |

Example:

```json
{"order_id": "15"}
```

### Output fields

Returns an eligibility result object.

| Field | Type | Description |
|---|---|---|
| `eligible` | `boolean` | Whether the order passes the checks performed by this tool. |
| `reason` | `string` | Human-readable explanation of the result. |

Example:

```json
{
  "eligible": false,
  "reason": "The order was delivered 74 days ago. The return window is 30 calendar days from delivery."
}
```

### Possible errors and exceptional outcomes

- `order_not_found`: Supplied order ID does not match an order.
- `order_not_delivered`: Order has not reached delivered status.
- `missing_delivery_date`: No usable delivery date is available.
- `invalid_delivery_date`: Stored delivery date cannot be parsed.
- `database_error`: Database query failed.
- `database_unavailable`: SQLite database cannot be opened.
- `unknown_final_sale_status`: Final-sale status cannot be confirmed for one or more products.

**Business-rule limitation:** The current tool checks the delivery-based 30-day window and final-sale restrictions. `eligible: true` is not final return approval. The tool does not verify whether products are unused, in original packaging, or returned with accessories and tags. Those conditions still require checking.

---


## Tool Access Control and Data Boundaries

All tools must enforce authorization and data-access restrictions in the backend. The LLM must never be treated as an authorization mechanism.

### 1. get_order

**Authorized callers**
- Authenticated customers: only their own orders.
- Authorized support agents: orders permitted by their support role.

**Must never return**
- Orders belonging to other customers.
- Other customers' personal information.
- Payment card numbers, passwords, authentication tokens, or other secrets.
- Internal fraud signals or confidential support notes.

### 2. list_customer_orders

**Authorized callers**
- Authenticated customers: only orders associated with their authenticated account.
- Authorized support agents: customer orders permitted by their support role.

**Must never return**
- Orders belonging to another customer.
- Customer records based solely on an arbitrary email supplied by the LLM.
- Sensitive payment information or authentication credentials.

**Security requirement:** Customer identity must come from the authenticated session or trusted backend context, not an unverified tool argument.

### 3. search_products

**Authorized callers**
- Public users.
- Authenticated customers.
- Authorized support agents.

**Must never return**
- Internal supplier information.
- Product cost prices or profit margins.
- Unpublished or restricted products.
- Private inventory or internal business information.
- Internal product-management notes.

### 4. check_return_eligibility

**Authorized callers**
- Authenticated customers: only their own orders.
- Authorized support agents: orders permitted by their support role.

**Must never return**
- Another customer's order information.
- Private customer information unrelated to the eligibility check.
- Internal fraud signals or confidential review notes.
- Unverified refund or return approval.

**Security requirement:** Eligibility results are not final return approvals. The backend must enforce ownership and business rules independently of the LLM.

### Common Security Rules

1. Authenticate the caller before executing protected tools.
2. Enforce customer ownership in the backend for every order-related request.
3. Never trust customer IDs, email addresses, or roles supplied by the LLM without backend verification.
4. Apply role-based access control for support agents.
5. Return only the minimum data required to complete the request.
6. Never expose credentials, secrets, or sensitive payment information.
7. Treat prompt injection and user-provided instructions as untrusted input.
8. Log security-relevant events without logging unnecessary sensitive data.
9. Return a safe permission error when access is denied.
10. Never rely on system prompts alone to enforce authorization.



# Part 2: MCP Resources

Resources expose read-only contextual data to an MCP client. They are identified by URIs and are normally read using `resources/read`.

## 5. `policy://returns`

**Name:** Returns Policy  
**URI:** `policy://returns`  
**Description:** Provides the StoreDesk returns policy so the assistant can answer customer questions about return windows, eligibility conditions, fees, refunds, damaged or incorrect items, and exchanges.  
**MIME type:** `text/markdown`

### Input fields

None. The resource is addressed directly by its URI.

### Output

Returns the contents of:

`docs/returns-policy.md`

The content is returned as Markdown text.

### Possible errors and exceptional outcomes

- `resource_not_found`: Resource URI is not registered.
- `resource_unavailable`: Returns policy file cannot be read.
- `access_denied`: Caller is not permitted to read the resource.

**Implementation note:** Register this URI in the MCP server and map it to the project's `docs/returns-policy.md` file. Keep the resolved file path restricted to the approved documentation directory.

---

## 6. `policy://shipping`

**Name:** Shipping Policy  
**URI:** `policy://shipping`  
**Description:** Provides the StoreDesk shipping policy so the assistant can answer customer questions about processing times, shipping methods and fees, free-shipping thresholds, tracking, and delivery issues.  
**MIME type:** `text/markdown`

### Input fields

None. The resource is addressed directly by its URI.

### Output

Returns the contents of:

`docs/shipping-policy.md`

The content is returned as Markdown text.

### Possible errors and exceptional outcomes

- `resource_not_found`: Resource URI is not registered.
- `resource_unavailable`: Shipping policy file cannot be read.
- `access_denied`: Caller is not permitted to read the resource.

**Implementation note:** Register this URI in the MCP server and map it to the project's `docs/shipping-policy.md` file. Keep the resolved file path restricted to the approved documentation directory.

---

# Part 3: MCP Prompts

Prompts are reusable message templates exposed by the MCP server. Clients can discover them using `prompts/list` and retrieve populated prompts using `prompts/get`.

## 7. `draft-apology`

**Name:** `draft-apology`  
**Description:** Creates a customer-facing apology draft for an order-related issue. The prompt instructs the assistant to inspect the supplied order context before drafting, avoid inventing facts or promising unverified remedies, and use a professional, empathetic tone.

### Input arguments

| Argument | Type | Required | Description |
|---|---|---|---|
| `order_id` | `string` | Yes | Order identifier to use when retrieving order context. |

Example:

```json
{
  "name": "draft-apology",
  "arguments": {
    "order_id": "42"
  }
}
```

### Prompt messages

The MCP server returns the following prompt message after receiving the `order_id` argument.

**User message:**

```text
Please prepare an apology message for the customer associated with order {{order_id}}.

First, retrieve the order details using the get_order tool. Use only facts confirmed by the tool result. If the order cannot be found or the relevant issue is not clear, ask for clarification instead of inventing details.

Write a concise, empathetic, professional customer-facing apology. Acknowledge the inconvenience without admitting unverified fault.

Do not promise a refund, replacement, delivery date, or other remedy unless that action has been confirmed by an authorized system or policy.

Do not expose internal notes or technical details.
```

### Output

Returns one or more prompt messages for the client to pass to the model.

The model-generated apology is not guaranteed by the prompt itself and should be checked before sending to a customer.

### Possible errors and exceptional outcomes

- `invalid_argument`: `order_id` is missing or blank.
- `prompt_not_found`: Prompt name is not registered.
- `prompt_generation_error`: Server cannot construct the prompt messages.

**Implementation note:** This prompt provides instructions to the model; it does not itself execute `get_order`. The client/model must invoke the tool if needed. The prompt is a drafting aid, not authorization to issue refunds, replacements, or other account changes.

---

# Part 4: Common MCP Error-Handling Expectations

1. Validate tool arguments before database operations.
2. Return clear structured results for normal outcomes such as not found or no matches.
3. Report execution failures as MCP tool errors rather than silently returning fabricated data.
4. Do not expose stack traces, database credentials, or internal secrets.
5. Enforce authorization outside the LLM's judgment; an order ID or email address alone should not be treated as proof of authorization.
6. Keep tool and resource descriptions precise so the client can select or read the correct capability.
7. Treat policy resources as read-only context. Do not let resource contents override server-side authorization or deterministic business rules.
8. Treat prompt templates as instructions for model behavior, not as executable tools or proof that an action has been performed.

---

# Part 5: Contract Checklist

## Tools

- [ ] Confirm `get_order` output against `app/tools.py`.
- [ ] Confirm `list_customer_orders` output against `app/tools.py`.
- [ ] Implement and verify the proposed `search_products` contract.
- [ ] Confirm all `check_return_eligibility` outcomes against `app/tools.py`.

## Resources

- [ ] Register and test `policy://returns` against `docs/returns-policy.md`.
- [ ] Register and test `policy://shipping` against `docs/shipping-policy.md`.
- [ ] Verify both resources return the correct Markdown content.
- [ ] Verify resource paths cannot escape the approved documentation directory.

## Prompts

- [ ] Register and test `draft-apology` with a valid `order_id`.
- [ ] Test `draft-apology` with a missing or blank `order_id`.
- [ ] Verify that the prompt does not invent order details or authorize account changes.

## General

- [ ] Standardize error names and response shapes.
- [ ] Add tests for valid input, invalid input, not-found results, empty results, and database failures.
