import ast
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import operator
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
    "create_mock_return_label",
    "calculate_order_refund",
    "calculator",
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
            "order_status": order["status"],
            "reason": (
                f"Order {order['id']} currently has status '{order['status']}'. "
                "The order must be delivered before a return can be evaluated."
            ),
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


_AST_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_AST_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_AST_FUNCS = {
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
}


def _eval_ast_node(node):
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _AST_BIN_OPS:
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponent out of range.")
        return _AST_BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _AST_UNARY_OPS:
        return _AST_UNARY_OPS[type(node.op)](_eval_ast_node(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _AST_FUNCS.get(node.func.id)
        if fn is None or node.keywords:
            raise ValueError(f"Unsupported function: {node.func.id}")
        args = [_eval_ast_node(arg) for arg in node.args]
        return fn(*args)
    raise ValueError("Unsupported mathematical expression.")


def calculator(expression):
    """Evaluate a basic mathematical arithmetic expression safely via AST."""
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("A mathematical expression string is required.")
    cleaned = expression.strip().replace("$", "").replace(",", "")
    tree = ast.parse(cleaned, mode="eval")
    value = _eval_ast_node(tree)
    if isinstance(value, float) and value.is_integer():
        formatted = int(value)
    elif isinstance(value, float):
        formatted = round(value, 6)
    else:
        formatted = value
    return {"expression": expression, "result": formatted}


def create_mock_return_label(order_id, caller_email):
    """Generate a mock return shipping label for an owned order."""
    order = get_owned_order(order_id, caller_email)
    if not order:
        return {
            "status": "error",
            "order_id": str(order_id),
            "error": "Order was not found or does not belong to you.",
        }
    return {
        "order_id": str(order["id"]),
        "label_id": f"MOCK-RET-{order['id']}",
        "label_url": f"https://storedesk.example.com/mock-labels/return-{order['id']}.pdf",
        "carrier": "StoreDesk Return Carrier (Mock)",
        "status": "generated",
        "note": (
            "Mock return label generated after preliminary eligibility check. "
            "Final return approval and refund remain subject to warehouse inspection."
        ),
    }


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_order_refund(
    order_id,
    caller_email,
    returned_items=None,
    discount_total=0.0,
    shipping_amount=0.0,
    faulty=False,
):
    """Calculate the refund breakdown for a full or partial return of an owned order."""
    order = get_owned_order(order_id, caller_email)
    if not order:
        return {
            "order_id": str(order_id),
            "error": "Order was not found or does not belong to you.",
        }

    order_items = order.get("items", [])
    if not order_items:
        return {
            "order_id": str(order["id"]),
            "error": "Order contains no items.",
        }

    original_subtotal = sum(
        Decimal(str(item["unit_price"])) * Decimal(str(item["quantity"]))
        for item in order_items
    )

    by_pid = {str(item.get("product_id")): item for item in order_items}
    by_name = {
        str(item.get("product_name") or item.get("name") or "").strip().lower(): item
        for item in order_items
    }

    selected_lines = []
    # Treat empty list or sentinel entries like {"name": "ALL"} as a full-order return.
    has_all_sentinel = bool(returned_items) and any(
        isinstance(req, dict)
        and (
            str(req.get("name", "")).strip().lower() in {"all", "full", "*"}
            or str(req.get("product_id", "")).strip().lower() in {"all", "full", "*"}
        )
        for req in returned_items
    )
    if returned_items and not has_all_sentinel:
        for req in returned_items:
            if not isinstance(req, dict):
                continue
            item = None
            if req.get("product_id") is not None:
                item = by_pid.get(str(req["product_id"]))
            if item is None and req.get("name"):
                item = by_name.get(str(req["name"]).strip().lower())
            if item is None:
                continue
            raw_qty = req.get("quantity")
            req_qty = int(raw_qty) if raw_qty is not None else int(item["quantity"])
            qty = max(0, min(req_qty, int(item["quantity"])))
            if qty > 0:
                selected_lines.append((item, qty))
    else:
        for item in order_items:
            if not item.get("final_sale"):
                selected_lines.append((item, int(item["quantity"])))

    returned_value = sum(
        Decimal(str(item["unit_price"])) * Decimal(str(qty))
        for item, qty in selected_lines
    )

    discount_dec = Decimal(str(discount_total or 0))
    shipping_dec = Decimal(str(shipping_amount or 0))
    is_faulty = bool(faulty)

    if original_subtotal > Decimal("0") and returned_value > Decimal("0"):
        discount_share = _money(discount_dec * (returned_value / original_subtotal))
    else:
        discount_share = Decimal("0.00")

    item_refund = _money(max(Decimal("0.00"), returned_value - discount_share))
    return_fee = Decimal("0.00") if is_faulty else Decimal("5.00")
    shipping_refund = _money(shipping_dec) if is_faulty else Decimal("0.00")
    refund_total = _money(max(Decimal("0.00"), item_refund - return_fee + shipping_refund))

    return {
        "order_id": str(order["id"]),
        "original_subtotal": float(_money(original_subtotal)),
        "returned_item_subtotal": float(_money(returned_value)),
        "discount_share": float(discount_share),
        "item_refund": float(item_refund),
        "return_fee": float(return_fee),
        "shipping_refund": float(shipping_refund),
        "refund_total": float(refund_total),
        "faulty": is_faulty,
        "returned_items": [
            {
                "product_id": item.get("product_id"),
                "name": item.get("product_name") or item.get("name"),
                "quantity": qty,
                "unit_price": float(item["unit_price"]),
            }
            for item, qty in selected_lines
        ],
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

    if tool_name == "create_mock_return_label":
        return create_mock_return_label(
            event["order_id"], caller_email
        )

    if tool_name == "calculate_order_refund":
        return calculate_order_refund(
            event["order_id"],
            caller_email,
            returned_items=event.get("returned_items"),
            discount_total=event.get("discount_total", 0.0),
            shipping_amount=event.get("shipping_amount", 0.0),
            faulty=event.get("faulty", False),
        )

    if tool_name == "calculator":
        return calculator(event["expression"])

    raise ValueError("Unsupported tool.")
