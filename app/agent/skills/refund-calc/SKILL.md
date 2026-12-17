
---
name: refund-calc
description: Calculate accurate customer refunds for full or partial product returns. Use whenever a customer asks about refund amounts, return deductions, discounts, return fees, or original shipping refunds.
---

# Refund Calculator Skill

## When to use this skill

Use this skill whenever:
- A customer asks how much money they will receive for a return.
- A customer requests a full or partial item return.
- A refund includes a discount allocation.
- A return fee must be deducted.
- A customer asks whether original shipping is refundable.

Do not estimate or calculate refund amounts using mental arithmetic or an LLM response.

Always use the Python function in `calc.py` as the source of truth.

## Refund rules

### 1. Returned item value

Calculate the value of the returned quantity:

Returned item value = Unit price × Returned quantity

For partial returns, calculate only the quantity being returned.

### 2. Discount allocation

Allocate the original order discount proportionally to the returned items:

Discount share =
Order discount × (Returned item value / Original order subtotal)

Subtract the discount share from the returned item value.

Use the exact result returned by `calc.py`.

### 3. Return fee

A standard $5 return fee applies once per approved return request.

Under the existing StoreDesk policy, waive this fee for confirmed fulfillment errors or confirmed product defects.

Do not treat an unverified customer allegation as a confirmed defect.

### 4. Original shipping

Original shipping is not refundable for standard customer-initiated returns.

Refund original shipping only when the item is confirmed faulty or the return is due to a confirmed StoreDesk fulfillment error.

### 5. Final refund formula

Refund =
Returned item value
- Discount share
- Return fee
+ Shipping refund

Never return a negative refund amount.

## Python calculation

Use the function:

`calculate_refund(order: dict)`

Implementation: `calc.py` in this skill directory.

Expected input structure:

```python
{
    "items": [
        {
            "product_id": 1,
            "name": "Example Product",
            "quantity": 2,
            "unit_price": 50.00
        },
        {
            "product_id": 2,
            "name": "Another Product",
            "quantity": 1,
            "unit_price": 100.00
        }
    ],
    "returned_items": [
        {
            "product_id": 1,
            "quantity": 1
        }
    ],
    "discount_total": 20.00,
    "shipping_amount": 8.00,
    "faulty": False
}
```

If `returned_items` is omitted, the calculator treats all order items as returned.

Optional fields:
- `discount_total`: defaults to zero when not supplied.
- `shipping_amount`: defaults to zero when not supplied.
- `faulty`: defaults to false. Set to true only for a confirmed faulty item or fulfillment error.

The function returns a breakdown containing:
- Returned item subtotal
- Discount share
- Item refund
- Return fee
- Shipping refund
- Final refund total

The returned `refund_total` is authoritative.

## Worked example

Order:
- Two products at $50 each.
- One product at $100.
- Original order subtotal: $200.
- Original order discount: $20.
- Customer returns one $50 product.
- Standard return fee: $5.
- Original shipping: $8.
- Item is not faulty.

Calculation:

1. Returned item value = $50.
2. Discount share = $20 × ($50 / $200) = $5.
3. Item refund = $50 - $5 = $45.
4. Return fee = $5.
5. Shipping refund = $0 because the item is not faulty.

Final refund:

$45 - $5 + $0 = **$40.00**

## Agent response rules

- State the exact refund amount returned by `calculate_refund`.
- Explain the returned item value, discount share, return fee, and shipping refund.
- Do not invent discount or shipping amounts.
- If order data is missing, ask for the necessary information.
- Never claim a refund has been processed merely because it has been calculated.
- A preliminary eligibility result is not final return authorization.
- Keep the response consistent with the official StoreDesk returns policy.
