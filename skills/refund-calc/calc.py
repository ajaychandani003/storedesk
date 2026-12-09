
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal("0.01")
RETURN_FEE = Decimal("5.00")


def to_money(value, field_name):
    """Convert a value to a validated two-decimal monetary amount."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Invalid monetary value for {field_name}")

    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{field_name} must be a non-negative finite amount")

    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_refund(order: dict) -> dict:
    """
    Calculate a refund for all or selected items in an order.

    Expected input:
        {
            "items": [
                {
                    "product_id": 1,
                    "quantity": 2,
                    "unit_price": 49.99
                }
            ],
            "returned_items": [
                {
                    "product_id": 1,
                    "quantity": 1
                }
            ],
            "discount_total": 10.00,
            "shipping_amount": 8.00,
            "faulty": False
        }

    If returned_items is omitted, all order items are returned.

    faulty=True means the fault or fulfillment error has been
    confirmed, not merely reported by the customer.
    """

    if not isinstance(order, dict):
        raise ValueError("Order must be a dictionary")

    items = order.get("items")

    if not isinstance(items, list) or not items:
        raise ValueError("Order must contain at least one item")

    purchased = {}
    order_subtotal = Decimal("0.00")

    for item in items:
        product_id = item.get("product_id")
        quantity = item.get("quantity")

        if product_id is None:
            raise ValueError("Every order item needs a product_id")

        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Item quantity must be a positive integer")

        if product_id in purchased:
            raise ValueError(f"Duplicate product_id in order: {product_id}")

        unit_price = to_money(item.get("unit_price"), "unit_price")
        line_total = unit_price * quantity

        purchased[product_id] = {
            "quantity": quantity,
            "unit_price": unit_price,
            "name": item.get("name", str(product_id)),
        }

        order_subtotal += line_total

    returned_items = order.get("returned_items")

    if returned_items is None:
        returned_items = [
            {"product_id": product_id, "quantity": details["quantity"]}
            for product_id, details in purchased.items()
        ]

    if not isinstance(returned_items, list) or not returned_items:
        raise ValueError("At least one returned item is required")

    returned_subtotal = Decimal("0.00")
    returned_details = []

    for returned in returned_items:
        product_id = returned.get("product_id")
        quantity = returned.get("quantity")

        if product_id not in purchased:
            raise ValueError(f"Product {product_id} is not in this order")

        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Returned quantity must be a positive integer")

        original = purchased[product_id]

        if quantity > original["quantity"]:
            raise ValueError(
                f"Cannot return {quantity} units of product {product_id}; "
                f"only {original['quantity']} were purchased"
            )

        line_total = original["unit_price"] * quantity
        returned_subtotal += line_total

        returned_details.append({
            "product_id": product_id,
            "name": original["name"],
            "quantity": quantity,
            "unit_price": str(original["unit_price"]),
            "line_total": str(line_total.quantize(CENT)),
        })

    discount_total = to_money(
        order.get("discount_total", 0),
        "discount_total"
    )

    shipping_amount = to_money(
        order.get("shipping_amount", 0),
        "shipping_amount"
    )

    if discount_total > order_subtotal:
        raise ValueError("Discount cannot exceed the order subtotal")

    # Allocate the order discount proportionally to returned items.
    if order_subtotal > 0:
        discount_share = (
            discount_total * returned_subtotal / order_subtotal
        ).quantize(CENT, rounding=ROUND_HALF_UP)
    else:
        discount_share = Decimal("0.00")

    item_refund = max(
        Decimal("0.00"),
        returned_subtotal - discount_share
    )

    faulty = order.get("faulty", False)

    if not isinstance(faulty, bool):
        raise ValueError("faulty must be a boolean")

    # Existing StoreDesk policy waives the fee for confirmed defects/errors.
    if faulty:
        return_fee = Decimal("0.00")
        shipping_refund = shipping_amount
    else:
        # Do not charge a fee greater than the refundable item value.
        return_fee = min(RETURN_FEE, item_refund)
        shipping_refund = Decimal("0.00")

    refund_total = (
        item_refund - return_fee + shipping_refund
    ).quantize(CENT, rounding=ROUND_HALF_UP)

    return {
        "currency": "USD",
        "returned_items": returned_details,
        "returned_subtotal": str(returned_subtotal.quantize(CENT)),
        "discount_share": str(discount_share),
        "item_refund": str(item_refund.quantize(CENT)),
        "return_fee": str(return_fee.quantize(CENT)),
        "shipping_refund": str(shipping_refund.quantize(CENT)),
        "refund_total": str(refund_total),
        "faulty": faulty,
    }
