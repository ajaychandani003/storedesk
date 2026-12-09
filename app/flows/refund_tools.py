
import importlib.util
import json
import sqlite3
from pathlib import Path

from strands import tool


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "data" / "store.db"
CALCULATOR_PATH = (
    PROJECT_ROOT / "skills" / "refund-calc" / "calc.py"
)

# Load the calculator implemented inside the refund-calc skill.
spec = importlib.util.spec_from_file_location(
    "storedesk_refund_calc",
    CALCULATOR_PATH
)

if spec is None or spec.loader is None:
    raise RuntimeError("Could not load refund-calc skill")

refund_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refund_module)

calculate_refund = refund_module.calculate_refund


def normalize_name(value: str) -> str:
    """Normalize product names for matching."""
    words = value.casefold().strip().split()

    if words and words[-1].endswith("s"):
        words[-1] = words[-1][:-1]

    return " ".join(words)


@tool
def calculate_order_refund(
    order_id: str,
    returned_item_name: str = "ALL",
    returned_quantity: int = 0,
) -> dict:
    """
    Calculate an exact refund using the StoreDesk refund-calc skill.

    Use ALL to return every item in the order.
    For a partial return, provide the product name and quantity.

    Only delivered orders can be calculated.
    """
    print(
        f"[Refund Calculator] Executing for order={order_id}, "
        f"item={returned_item_name}, quantity={returned_quantity}"
    )
    


    try:
        order_number = int(order_id)
    except (TypeError, ValueError):
        return {"error": "Invalid order ID"}

    if not DATABASE_PATH.exists():
        return {"error": "StoreDesk database was not found"}

    with sqlite3.connect(DATABASE_PATH) as conn:
        row = conn.execute(
            """
            SELECT status, items_json
            FROM orders
            WHERE id = ?
            """,
            (order_number,),
        ).fetchone()

    if row is None:
        return {"error": f"Order {order_number} was not found"}

    status, items_json = row

    if status.lower() != "delivered":
        return {
            "error": "Refund calculation requires a delivered order",
            "order_status": status,
        }

    items = json.loads(items_json)

    order_data = {
        "items": items,
        "discount_total": 0,
        "shipping_amount": 0,
        "faulty": False,
    }

    if returned_item_name.strip().upper() != "ALL":
        normalized_requested = normalize_name(returned_item_name)

        matches = [
            item for item in items
            if normalize_name(item["name"]) == normalized_requested
        ]

        if len(matches) != 1:
            return {
                "error": (
                    "Could not uniquely identify the requested product "
                    "in this order"
                ),
                "available_products": [
                    item["name"] for item in items
                ],
            }

        if returned_quantity <= 0:
            return {
                "error": "Returned quantity must be greater than zero"
            }

        order_data["returned_items"] = [
            {
                "product_id": matches[0]["product_id"],
                "quantity": returned_quantity,
            }
        ]

    result = calculate_refund(order_data)
    print(
        f"[Refund Calculator] Exact refund: "
        f"${result['refund_total']}"
    )

    result["order_id"] = order_number
    result["data_notes"] = [
        "The StoreDesk database does not currently store order discounts.",
        "The StoreDesk database does not currently store original shipping amounts.",
        "Missing discount and shipping values were treated as zero.",
        "Faulty status requires separate confirmation; it was not assumed.",
    ]

    return result
