# StoreDesk Skills — Before and After Comparison

**Date:** December 9, 2026  
**Project:** StoreDesk Agentic AI Customer Support  
**Skills:** refund-calc, brand-voice

## 1. Objective

Evaluate whether adding reusable Agent Skills and a deterministic Python refund calculator improves StoreDesk customer support.

The evaluation covers:
- Refund calculation accuracy.
- Return fee and shipping policy communication.
- Consistent customer-facing tone.
- Actual execution of the Python refund calculator.

Five identical refund scenarios were tested before and after integration.

## 2. Implementation

### Files created

| File | Purpose |
|---|---|
| skills/refund-calc/SKILL.md | Refund calculation instructions and policy |
| skills/refund-calc/calc.py | Deterministic refund calculation |
| skills/brand-voice/SKILL.md | Customer communication guidelines |
| app/flows/refund_tools.py | Connects the calculator to StoreDesk agents |
| reports/skills.md | Before-and-after evaluation |

### Agent integration

- Returns label agent: refund-calc and brand-voice skills.
- Returns policy agent: brand-voice skill.
- Returns escalation agent: brand-voice skill.
- Product agent: brand-voice skill.
- Returns label agent receives the calculate_order_refund Python tool.

Strands AgentSkills provides skill discovery and instruction loading. The Python wrapper makes calc.py executable as an agent tool.

## 3. Baseline — Before skills

Five refund tickets were tested.

| Ticket | Order | Return request | Exact refund provided? |
|---|---:|---|---|
| 1 | 87 | All items | No |
| 2 | 46 | One Coffee Maker | No |
| 3 | 11 | One USB-C Hub | No |
| 4 | 34 | One Resistance Band | No |
| 5 | 60 | One Travel Backpack | No |

### Baseline observations

- Exact refund amounts provided: 0/5.
- Return fee mentioned: 5/5.
- Policy Checker passed: 5/5.
- Original shipping policy clearly explained: 3/4 tickets that explicitly requested it.
- The agent explained return conditions but did not calculate the actual refund.

## 4. After skills integration

The same five tickets were tested again.

| Ticket | Order | Returned item | Expected refund | Actual refund | Match |
|---|---:|---|---:|---:|---|
| 1 | 87 | All items | $464.96 | $464.96 | PASS |
| 2 | 46 | 1 Coffee Maker | $94.99 | $94.99 | PASS |
| 3 | 11 | 1 USB-C Hub | $34.99 | $34.99 | PASS |
| 4 | 34 | 1 Resistance Band | $9.99 | $9.99 | PASS |
| 5 | 60 | 1 Travel Backpack | $44.99 | $44.99 | PASS |

### Calculator execution evidence

Explicit execution logs were captured for four tickets:

- Order 87: $464.96
- Order 11: $34.99
- Order 34: $9.99
- Order 60: $44.99

Order 46 returned the expected $94.99, but its explicit execution log was not captured because logging was added after that test.

### After-skills observations

- Exact refund amounts provided: 5/5.
- All five displayed amounts matched calculator results.
- Return fee was correctly included.
- Policy Checker passed: 5/5.
- Refund calculation details were provided to customers.

## 5. Additional calculator tests

Two additional scenarios were tested directly against calc.py.

### Test A — Discount allocation

Input:
- Original order subtotal: $200.00
- Discount: $20.00
- Returned item value: $50.00
- Return fee: $5.00
- Original shipping: $8.00
- Faulty: false

Calculation:
- Discount share: $5.00
- Item refund: $45.00
- Return fee: $5.00
- Shipping refund: $0.00

**Expected and actual result: $40.00 — PASS**

### Test B — Confirmed faulty item

Input:
- Returned item value: $50.00
- Return fee: waived
- Original shipping: $8.00
- Faulty: true

Calculation:
- Item refund: $50.00
- Return fee: $0.00
- Shipping refund: $8.00

**Expected and actual result: $58.00 — PASS**

## 6. Brand voice evaluation

A product-agent test was performed:

Customer:
"What is the price of the Office Chair? Please give me a short, friendly and professional answer."

Assistant:
"The Office Chair is priced at $199.99. If you need any more information or assistance with other products, feel free to ask!"

Observed result:
- Warm and professional.
- Concise.
- No emojis.
- No blaming language.
- Product price matches the catalogue.

The response passed this manual brand-voice smoke test. Skill activation was not independently logged.

## 7. Before-and-after summary

| Metric | Before | After |
|---|---:|---:|
| Exact refund answers | 0/5 | 5/5 |
| Calculator amount matches | Not available | 5/5 |
| Return fee mentioned | 5/5 | 5/5 |
| Policy Checker passed | 5/5 | 5/5 |
| Shipping policy clearly explained on matched requests | 3/4 | 1/4 |

The biggest improvement is deterministic refund calculation. However, shipping-policy communication did not improve consistently and requires further prompt refinement.

## 8. Known limitations and improvements needed

### Missing order data

The existing SQLite database stores product ID, name, quantity and unit price inside items_json.

It does not store:
- Order-level discount totals.
- Original shipping amounts.

The refund tool currently defaults missing discount and shipping amounts to zero and returns data_notes explaining these limitations.

For production use, these fields should be obtained from the actual order source.

### Fault confirmation

The calculator supports a confirmed faulty-item flag and correctly waives the return fee and refunds shipping when that flag is true.

However, the current database wrapper sets faulty=False by default. A verified support decision must be connected before faulty-item calculations can be used in the live returns workflow.

### Customer communication

Some after-skills responses still need improvement:

- Order 46: final response omitted the shipping policy.
- Order 34: final response said it could not explain the shipping policy.
- Orders 34 and 87: wording suggested confirmed eligibility or preliminary approval rather than clearly saying preliminary eligibility.
- Order 87: internal specialist logs included a literal thinking tag, although it was not included in the final customer response.

These should be addressed before production deployment.

## 9. Conclusion

The refund-calc skill and Python calculator improved refund amount accuracy from 0/5 to 5/5 in the customer-facing responses.

The calculator uses Decimal for currency precision, allocates discounts proportionally, applies the standard return fee, and supports shipping refunds for confirmed faulty-item cases.

The brand-voice skill was integrated into the product and customer-facing returns agents. The product-agent smoke test produced a concise and professional response.

**Overall result:** Core refund-calculation objective achieved in the five test cases. Further work is needed to improve consistent shipping-policy explanations, connect verified fault data, and eliminate misleading approval wording.
