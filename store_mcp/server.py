import sys
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from mcp.server.fastmcp import FastMCP

from app.tools import (
    get_order as get_order_data,
    list_customer_orders as get_customer_orders_data,
    search_products as search_products_data,
    check_return_eligibility as check_return_data,
)


def validate_order_id(order_id: str) -> str:
    """Validate and normalize an order ID."""

    if not isinstance(order_id, str):
        raise ValueError("Invalid order_id: must be a string.")

    order_id = order_id.strip()

    if not order_id:
        raise ValueError("Invalid order_id: order ID is required.")

    if not re.fullmatch(r"[1-9]\d{0,9}", order_id):
        raise ValueError(
            "Invalid order_id: must be a positive numeric ID "
            "containing at most 10 digits."
        )

    return order_id


def validate_email(email: str) -> str:
    """Validate and normalize an email address."""

    if not isinstance(email, str):
        raise ValueError("Invalid email: must be a string.")

    email = email.strip()

    if not email:
        raise ValueError("Invalid email: email address is required.")

    if len(email) > 254:
        raise ValueError("Invalid email: maximum length is 254 characters.")

    email_pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

    if not re.fullmatch(email_pattern, email):
        raise ValueError("Invalid email: please provide a valid email address.")

    return email


def validate_search_query(query: str) -> str:
    """Validate and normalize a product search query."""

    if not isinstance(query, str):
        raise ValueError("Invalid query: must be a string.")

    query = query.strip()

    if not query:
        raise ValueError("Invalid query: search query is required.")

    if len(query) > 100:
        raise ValueError("Invalid query: maximum length is 100 characters.")

    return query


def validate_search_limit(limit: int) -> int:
    """Validate product search result limit."""

    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Invalid limit: must be an integer.")

    if not 1 <= limit <= 50:
        raise ValueError("Invalid limit: must be between 1 and 50.")

    return limit


def validate_category(category: str | None) -> str | None:
    """Validate an optional product category."""

    if category is None:
        return None

    if not isinstance(category, str):
        raise ValueError("Invalid category: must be a string.")

    category = category.strip()

    if not category:
        raise ValueError("Invalid category: cannot be empty.")

    if len(category) > 50:
        raise ValueError("Invalid category: maximum length is 50 characters.")

    return category


# Create the MCP server
mcp = FastMCP(
    "StoreDesk MCP Server",
    host="127.0.0.1",
    port=8000,
)


@mcp.tool()
def get_order(order_id: str) -> dict | None:
    """
    Retrieve details of a specific existing order using its order ID.

    Use this tool when the customer explicitly asks about:
    - Order status
    - Order details or items
    - Order creation or delivery information
    - Whether an order has been delivered

    Do NOT use this tool when:
    - The customer only mentions an order number incidentally.
    - The customer asks about product prices or catalogue information.
    - The customer asks about general shipping or return policies.
    - The customer asks whether an order is eligible for return.
      Use check_return_eligibility for that question instead.

    Pass the order ID exactly as supplied by the customer.
    Never silently change, normalize, or guess an order ID.
    """
    order_id = validate_order_id(order_id)

    return get_order_data(order_id)


@mcp.tool()
def list_customer_orders(email: str) -> list[dict]:
    """
    Retrieve the order history associated with a customer's email address.

    Use this tool when the customer explicitly asks to:
    - View their previous orders
    - List all orders
    - Check their order history

    Do NOT use this tool for retrieving one specific order.
    Use get_order for a specific order ID.

    An email address alone does not prove customer identity.
    Authentication and authorization must be enforced by the
    application before exposing customer order information.
    """
    email = validate_email(email)

    return get_customer_orders_data(email)


@mcp.tool()
def search_products(
    query: str,
    limit: int = 10,
    category: str | None = None,
) -> list[dict]:
    """
    Search the product catalogue using a product name, keyword,
    or product category.

    Use this tool when the customer asks about:
    - Product prices
    - Product availability in the catalogue
    - Product names or details
    - Products in a particular category
    - Finding or comparing catalogue products

    If the customer asks about a product price, use this tool
    even if they incidentally mention an order number.

    Do NOT use this tool to retrieve a customer's purchased items
    or order history. Use get_order or list_customer_orders
    for those requests.
    """
    query = validate_search_query(query)
    limit = validate_search_limit(limit)
    category = validate_category(category)

    return search_products_data(
        query=query,
        limit=limit,
        category=category,
    )



@mcp.tool(
    description="""
    Perform a preliminary return eligibility check for a specific order.

    USE this tool ONLY when the customer explicitly asks whether
    a particular order or its items can be returned.

    DO NOT use this tool for:
    - General return-window questions.
    - General return-policy questions.
    - Return fees or refund timelines.
    - Messages that merely mention an order number.

    For general policy questions, answer directly using the
    return policy instructions in the system prompt.

    Preserve the exact order ID supplied by the customer.
    Never modify or normalize an order ID.

    This tool performs a preliminary eligibility check only.
    It does not approve or process a return.
    """
)
def check_return_eligibility(order_id: str) -> dict:
    order_id = validate_order_id(order_id)

    return check_return_data(order_id)





def read_policy_file(filename: str) -> str:
    """
    Read an approved StoreDesk policy document.

    Only fixed, allowlisted filenames are used by the resources.
    """
    allowed_files = {
        "returns-policy.md",
        "shipping-policy.md",
    }

    if filename not in allowed_files:
        raise ValueError("Policy file is not allowed.")

    policy_path = PROJECT_ROOT / "docs" / filename

    if not policy_path.is_file():
        raise FileNotFoundError(f"Policy document not found: {filename}")

    return policy_path.read_text(encoding="utf-8")


@mcp.resource(
    "policy://returns",
    name="Returns Policy",
    description="StoreDesk returns, refunds, and return eligibility policy."
)
def returns_policy() -> str:
    """Read the StoreDesk returns policy."""
    return read_policy_file("returns-policy.md")


@mcp.resource(
    "policy://shipping",
    name="Shipping Policy",
    description="StoreDesk shipping methods, costs, processing, and delivery policy."
)
def shipping_policy() -> str:
    """Read the StoreDesk shipping policy."""
    return read_policy_file("shipping-policy.md")


    

@mcp.prompt()
def draft_apology(order_id: str) -> str:
    """
    Generate instructions for drafting an apology to a customer.

    The model should retrieve the order using the get_order tool
    before drafting the apology.
    """
    order_id = validate_order_id(order_id)

    return f"""
You are a professional and empathetic customer support agent
for Acme Outdoor.

The customer needs an apology regarding order {order_id}.

Instructions:

1. First, retrieve the order using the get_order tool.
2. Use only facts confirmed by the tool response.
3. If the order cannot be found, do not invent order details.
   Ask the customer for clarification.
4. Acknowledge the customer's inconvenience.
5. Write a concise, professional and empathetic apology.
6. Do not promise refunds, replacements, or delivery dates
   unless they have been explicitly confirmed.
7. Do not reveal internal notes, technical details,
   or confidential business information.

Return only the customer-facing apology.
"""




if __name__ == "__main__":
    mcp.run(transport="stdio")
