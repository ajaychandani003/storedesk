import json
from datetime import date, datetime
from pathlib import Path

DATA_PATH = Path(__file__).parent / "store_data.json"

CALLER_EMAIL_HEADER = "x-customer-email"

with DATA_PATH.open(encoding="utf-8") as file:
    STORE = json.load(file)

CUSTOMERS = {str(c["id"]): c for c in STORE["customers"]}
PRODUCTS = {str(p["id"]): p for p in STORE["products"]}

TOOL_NAMES = {
    "get_order",
    "list_customer_orders",
    "search_products",
    "check_return_eligibility",
}


def get_caller_email(context):
    """Read customer identity injected by the trusted Gateway interceptor."""

    custom = getattr(
        getattr(context, "client_context", None), "custom", {}
    ) or {}

    headers = custom.get("bedrockAgentCorePropagatedHeaders", {})

    if isinstance(headers, str):
        headers = json.loads(headers)

    email = headers.get(CALLER_EMAIL_HEADER)

    if not email or not isinstance(email, str):
        raise PermissionError("Authenticated customer identity required.")

    return email.strip().lower()


def get_tool_name(context):
    custom = getattr(
        getattr(context, "client_context", None), "custom", {}
    ) or {}

    full_name = custom.get("bedrockAgentCoreToolName", "")

    for name in TOOL_NAMES:
        if full_name.endswith(f"___{name}") or full_name == name:
            return name

    raise ValueError("Unknown tool.")


def get_owned_order(order_id, caller_email):
    """Return an order only when it belongs to the authenticated customer."""

    order = next(
        (o for o in STORE["orders"] if str(o["id"]) == str(order_id)),
        None,
    )

    if not order:
        return None

    customer = CUSTOMERS.get(str(order["customer_id"]))

    if not customer:
        return None

    if customer["email"].strip().lower() != caller_email:
        return None

    result = dict(order)
    result["customer_name"] = customer["name"]
    result["customer_email"] = customer["email"]

    items = []

    for original in order.get("items", []):
        item = dict(original)
        product = PRODUCTS.get(str(item.get("product_id")))

        if product:
            item["product_name"] = product["name"]
            item["final_sale"] = bool(product["final_sale"])
        else:
            item["product_name"] = item.get("name")
            item["final_sale"] = None

        items.append(item)

    result["items"] = items
    return result


def get_order(order_id, caller_email):
    return get_owned_order(order_id, caller_email)


def list_customer_orders(caller_email):
    customer = next(
        (
            c for c in STORE["customers"]
            if c["email"].strip().lower() == caller_email
        ),
        None,
    )

    if not customer:
        return []

    orders = [
        o for o in STORE["orders"]
        if str(o["customer_id"]) == str(customer["id"])
    ]

    return [
        {
            "id": o["id"],
            "status": o["status"],
            "created_at": o["created_at"],
            "customer_name": customer["name"],
            "customer_email": customer["email"],
            "items": o.get("items", []),
        }
        for o in sorted(
            orders,
            key=lambda x: x["created_at"],
            reverse=True,
        )
    ]


def search_products(query=None, limit=10, category=None):
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Limit must be an integer.")

    if not 1 <= limit <= 50:
        raise ValueError("Limit must be between 1 and 50.")

    query = query.strip().lower() if query else None
    category = category.strip().lower() if category else None

    if not query and not category:
        raise ValueError("Provide a search query or category.")

    results = []

    for product in STORE["products"]:
        name = product["name"].lower()
        product_category = product["category"].lower()

        if query and query not in name and query not in product_category:
            continue

        if category and category != product_category:
            continue

        results.append(product)

    return results[:limit]


def check_return_eligibility(order_id, caller_email):
    order = get_owned_order(order_id, caller_email)

    if not order:
        return {
            "eligible": False,
            "reason": "Order was not found or does not belong to you.",
        }

    if order["status"].lower() != "delivered":
        return {
            "eligible": False,
            "reason": "The order must be delivered before a return can be evaluated.",
        }

    items = order["items"]

    if not items:
        return {"eligible": False, "reason": "The order has no items."}

    delivered_at = order.get("delivered_at")

    if not delivered_at:
        return {
            "eligible": False,
            "reason": "Actual delivery date is unavailable.",
        }

    try:
        delivery_date = datetime.fromisoformat(
            delivered_at.replace("Z", "+00:00")
        ).date()
    except (ValueError, AttributeError):
        return {
            "eligible": False,
            "reason": "A valid delivery date is unavailable.",
        }

    days = (date.today() - delivery_date).days

    if days < 0 or days > 30:
        return {
            "eligible": False,
            "reason": "The order is outside the 30-day return window.",
        }

    if any(item.get("final_sale") is None for item in items):
        return {
            "eligible": False,
            "reason": "Could not verify final-sale status.",
        }

    returnable = [i for i in items if i.get("final_sale") is False]
    final_sale = [i for i in items if i.get("final_sale") is True]

    if not returnable:
        return {
            "eligible": False,
            "reason": "All items are final-sale items.",
        }

    return {
        "eligible": True,
        "reason": (
            f"Eligible for return. {len(returnable)} item(s) "
            f"can be returned; {len(final_sale)} final-sale "
            "item(s) are excluded."
        ),
    }


def lambda_handler(event, context):
    # Gateway validates the JWT. This Lambda trusts only the
    # token propagated through the configured Gateway header.
    caller_email = get_caller_email(context)
    tool_name = get_tool_name(context)

    if tool_name == "get_order":
        return get_order(event["order_id"], caller_email)

    if tool_name == "list_customer_orders":
        return list_customer_orders(caller_email)

    if tool_name == "search_products":
        return search_products(
            event.get("query"),
            event.get("limit", 10),
            event.get("category"),
        )

    if tool_name == "check_return_eligibility":
        return check_return_eligibility(
            event["order_id"], caller_email
        )

    raise ValueError("Unsupported tool.")
