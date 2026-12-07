
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path


# --------------------------------------------------
# Database configuration
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "store.db"


def get_connection():
    """Create a connection to the StoreDesk SQLite database."""
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Store database not found: {DB_PATH}. "
            "Run your database seed script first."
        )

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def parse_date(value):
    """Convert an ISO date/datetime string into a date."""
    if not value:
        return None

    try:
        # Supports timestamps ending in Z as well.
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).date()
    except (ValueError, TypeError, AttributeError):
        try:
            return date.fromisoformat(value)
        except (ValueError, TypeError):
            return None


def parse_items(items_json):
    """Safely parse an order's JSON item list."""
    try:
        items = json.loads(items_json or "[]")
    except (json.JSONDecodeError, TypeError):
        raise ValueError("Order contains invalid items_json.")

    if not isinstance(items, list):
        raise ValueError("Order items_json must contain a JSON list.")

    return items


# --------------------------------------------------
# Tool 1: Get one order
# --------------------------------------------------

def get_order(order_id: str):
    """
    Get an order by its ID, including customer and product details.

    Returns a dictionary or None if the order does not exist.
    """
    with get_connection() as connection:

        order = connection.execute(
            """
            SELECT
                o.id,
                o.customer_id,
                o.status,
                o.created_at,
                o.items_json,
                c.name AS customer_name,
                c.email AS customer_email
            FROM orders o
            LEFT JOIN customers c
                ON c.id = o.customer_id
            WHERE o.id = ?
            """,
            (order_id,)
        ).fetchone()

        if order is None:
            return None

        result = dict(order)
        items = parse_items(result.pop("items_json"))

        # Add final-sale information from the products table.
        for item in items:
            product = connection.execute(
                """
                SELECT name, final_sale
                FROM products
                WHERE id = ?
                """,
                (item.get("product_id"),)
            ).fetchone()

            if product:
                item["product_name"] = product["name"]
                item["final_sale"] = bool(product["final_sale"])
            else:
                item["product_name"] = item.get("name")
                item["final_sale"] = None

        result["items"] = items

        # Return delivery date when the database has this column.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(orders)"
            ).fetchall()
        }

        if "delivered_at" in columns:
            delivery = connection.execute(
                "SELECT delivered_at FROM orders WHERE id = ?",
                (order_id,)
            ).fetchone()
            result["delivered_at"] = delivery["delivered_at"]

        return result


# --------------------------------------------------
# Tool 2: List a customer's orders
# --------------------------------------------------

def list_customer_orders(email: str):
    """
    List all orders belonging to a customer email address.

    Returns a list of order dictionaries.
    Returns an empty list if the customer or orders do not exist.
    """
    with get_connection() as connection:

        orders = connection.execute(
            """
            SELECT
                o.id,
                o.status,
                o.created_at,
                c.name AS customer_name,
                c.email AS customer_email,
                o.items_json
            FROM orders o
            INNER JOIN customers c
                ON c.id = o.customer_id
            WHERE LOWER(c.email) = LOWER(?)
            ORDER BY o.created_at DESC
            """,
            (email.strip(),)
        ).fetchall()

        results = []

        for order in orders:
            result = dict(order)
            items = parse_items(result.pop("items_json"))

            result["items"] = items
            results.append(result)

        return results


# --------------------------------------------------
# Tool 3: Check return eligibility
# --------------------------------------------------

def check_return_eligibility(order_id: str):
    """
    Check return eligibility using StoreDesk's policy:

    - The order must have been delivered.
    - The return must be requested within 30 calendar days
      of delivery.
    - Final-sale items cannot be returned for change of mind.

    Returns:
        {
            "eligible": bool,
            "reason": str
        }
    """
    order = get_order(order_id)

    if order is None:
        return {
            "eligible": False,
            "reason": f"Order {order_id} was not found."
        }

    if order["status"].lower() != "delivered":
        return {
            "eligible": False,
            "reason": (
                f"Order status is '{order['status']}'. "
                "The order must be delivered before a return "
                "can be evaluated."
            )
        }

    items = order["items"]

    if not items:
        return {
            "eligible": False,
            "reason": "The order has no items to return."
        }

   # Return eligibility must be calculated from the actual delivery date.
    delivery_date = order.get("delivered_at")

    if not delivery_date:
        return {
            "eligible": False,
            "reason": (
                "The actual delivery date is unavailable. "
                "Return eligibility cannot be confirmed."
            )
        }

    parsed_delivery_date = parse_date(delivery_date)

    if parsed_delivery_date is None:
        return {
            "eligible": False,
            "reason": (
                "A valid delivery date is unavailable. "
                "Return eligibility cannot be confirmed."
            )
        }

    today = date.today()
    days_since_delivery = (today - parsed_delivery_date).days

    if days_since_delivery < 0:
        return {
            "eligible": False,
            "reason": "The recorded delivery date is in the future."
        }

    if days_since_delivery > 30:
        return {
            "eligible": False,
            "reason": (
                f"The order was delivered {days_since_delivery} days ago. "
                "The return window is 30 calendar days from delivery."
            )
        }

    # Check final-sale products.
    final_sale_items = [
        item for item in items
        if item.get("final_sale") is True
    ]

    unknown_sale_status = [
        item for item in items
        if item.get("final_sale") is None
    ]

    if unknown_sale_status:
        return {
            "eligible": False,
            "reason": (
                "Could not verify final-sale status for every item. "
                "Return eligibility cannot be confirmed."
            )
        }

    returnable_items = [
        item for item in items
        if item.get("final_sale") is False
    ]

    if not returnable_items:
        return {
            "eligible": False,
            "reason": (
                "All items in this order are final-sale items. "
                "Final-sale items are excluded from change-of-mind returns."
            )
        }

   

        if final_sale_items:
            return {
                "eligible": True,
                "reason": (
                    f"Eligible for return within the 30-day window. "
                    f"{len(returnable_items)} item(s) can be returned; "
                    f"{len(final_sale_items)} final-sale item(s) are excluded."
                )
        }

    return {
        "eligible": True,
        "reason": (
            f"Eligible for return. The order is within the 30-day "
            f"return window ({days_since_delivery} days). "
            f"No final-sale items were found."
        )
    }



def search_products(
    query: str | None = None,
    limit: int = 10,
    category: str | None = None
) -> list[dict]:
    """Search products by name or category."""

    if not 1 <= limit <= 50:
        raise ValueError("Limit must be between 1 and 50.")

    if query is not None:
        query = query.strip()
        if not query:
            query = None

    if category is not None:
        category = category.strip()
        if not category:
            category = None

    if query is None and category is None:
        raise ValueError("Please provide a search query or category.")

    sql = """
        SELECT id, name, category, price, final_sale
        FROM products
        WHERE 1 = 1
    """

    params = []

    if query:
        sql += " AND (name LIKE ? OR category LIKE ?)"
        params.extend([f"%{query}%", f"%{query}%"])

    if category:
        sql += " AND LOWER(TRIM(category)) = LOWER(?)"
        params.append(category)

    sql += " ORDER BY name LIMIT ?"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    return [
        {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "price": row["price"],
            "final_sale": row["final_sale"],
        }
        for row in rows
    ]
