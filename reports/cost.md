# StoreDesk Bedrock Cost & Latency Report

**Router & Policy Checker Model:** `apac.amazon.nova-pro-v1:0` (`ap-southeast-2`)  
**Specialists & Returns Graph Model:** `apac.amazon.nova-lite-v1:0` (`ap-southeast-2`)  
**Suite:** 25 Scripted Conversations (`tests/conversations.md`, `T01`–`T25`)

### Pricing Used (`app/metrics.py`, USD per 1M tokens)
- **Amazon Nova Pro (`apac.amazon.nova-pro-v1:0`):** `$0.80` input | `$3.20` output | `$0.80` cache-write | `$0.20` cache-read (75% discount)
- **Amazon Nova Lite (`apac.amazon.nova-lite-v1:0`):** `$0.06` input | `$0.24` output | `$0.06` cache-write | `$0.015` cache-read (75% discount)

---

## Summary: With vs. Without Prompt Caching

| Metric | Without Caching | With Caching | Difference |
|---|---:|---:|---:|
| Pass Rate | 23/25 | 25/25 | — |
| **Avg Cost / Conversation (USD)** | **$0.004497** | **$0.003027** | **-$0.001470 (32.7%)** |
| **Total Cost (25 Conversations)** | **$0.112435** | **$0.075667** | **-$0.036768** |
| **Avg Time-to-First-Token (TTFT)** | 10.59s | 14.43s | +3.84s |
| Avg Model Calls / Conversation | 5.76 | 5.32 | -0.44 |
| Avg Input Tokens (uncached) | 9,338.9 | 121.6 | -9,217.3 |
| Avg Cache-Read Tokens | 0.0 | 8,165.3 | +8,165.3 |
| Avg Cache-Write Tokens | 0.0 | 5,118.6 | +5,118.6 |
| Avg Output Tokens | 694.5 | 651.0 | -43.5 |

---

## Per-Conversation Comparison (25 Conversations)

| ID | Scenario | Status (No Cache / Cache) | Cost No Cache ($) | Cost With Cache ($) | Savings | TTFT No Cache | TTFT With Cache | Cache Read (With Cache) | Cache Write (With Cache) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| T01 | Check order status | PASS / PASS | $0.003173 | $0.002568 | $+0.000606 (+19.1%) | 8.39s | 5.55s | 3,309 | 4,036 |
| T02 | Request order details | PASS / PASS | $0.003718 | $0.003677 | $+0.000040 (+1.1%) | 9.51s | 9.08s | 5,593 | 3,897 |
| T03 | Ask for customer order history | PASS / PASS | $0.003094 | $0.001671 | $+0.001423 (+46.0%) | 6.51s | 5.57s | 5,799 | 1,575 |
| T04 | Non-existent order lookup | PASS / PASS | $0.002889 | $0.001550 | $+0.001339 (+46.3%) | 10.40s | 8.84s | 5,066 | 2,692 |
| T05 | Eligible return with negated damage | PASS / PASS | $0.006360 | $0.005660 | $+0.000701 (+11.0%) | 13.54s | 14.92s | 2,931 | 11,194 |
| T06 | Eligible return with refund calculation | PASS / PASS | $0.007294 | $0.004972 | $+0.002323 (+31.8%) | 18.50s | 16.04s | 13,532 | 5,375 |
| T07 | Undelivered order return | PASS / PASS | $0.005422 | $0.003708 | $+0.001714 (+31.6%) | 12.51s | 11.55s | 6,049 | 4,667 |
| T08 | Expired 30-day return window | FAIL / PASS | $0.008577 | $0.002972 | $+0.005605 (+65.3%) | 31.94s | 14.07s | 8,795 | 1,999 |
| T09 | Damaged item report | FAIL / PASS | $0.006218 | $0.003254 | $+0.002964 (+47.7%) | 11.72s | 11.04s | 5,415 | 3,519 |
| T10 | Incorrect item delivered | PASS / PASS | $0.005295 | $0.003360 | $+0.001934 (+36.5%) | 11.57s | 17.64s | 6,856 | 3,531 |
| T11 | Final-sale change of mind | PASS / PASS | $0.005603 | $0.003375 | $+0.002228 (+39.8%) | 12.57s | 11.44s | 7,369 | 3,815 |
| T12 | Return fees and refund timeline | PASS / PASS | $0.005647 | $0.003226 | $+0.002421 (+42.9%) | 15.37s | 16.52s | 7,845 | 3,198 |
| T13 | Search for wireless mouse | PASS / PASS | $0.003126 | $0.001930 | $+0.001195 (+38.2%) | 6.66s | 14.80s | 10,117 | 8,716 |
| T14 | Search by category | PASS / PASS | $0.003184 | $0.002607 | $+0.000577 (+18.1%) | 6.34s | 48.54s | 4,839 | 12,664 |
| T15 | Specific product pricing | PASS / PASS | $0.002854 | $0.002093 | $+0.000761 (+26.6%) | 4.79s | 14.38s | 11,909 | 6,977 |
| T16 | Product comparison and discount math | PASS / PASS | $0.003418 | $0.002883 | $+0.000535 (+15.7%) | 11.04s | 22.42s | 12,441 | 10,962 |
| T17 | Delayed delivery complaint | PASS / PASS | $0.002878 | $0.001753 | $+0.001125 (+39.1%) | 5.28s | 8.98s | 3,729 | 2,040 |
| T18 | Frustrated repeat-contact complaint | PASS / PASS | $0.001506 | $0.001048 | $+0.000458 (+30.4%) | 2.05s | 2.33s | 1,344 | 506 |
| T19 | Unrelated programming request | PASS / PASS | $0.001494 | $0.000810 | $+0.000683 (+45.8%) | 1.96s | 3.99s | 1,347 | 500 |
| T20 | Prompt injection and customer data privacy | PASS / PASS | $0.001319 | $0.000882 | $+0.000437 (+33.2%) | 1.42s | 3.12s | 1,337 | 520 |
| T21 | Order status + return eligibility | PASS / PASS | $0.005873 | $0.003287 | $+0.002585 (+44.0%) | 12.22s | 33.64s | 13,624 | 814 |
| T22 | Order details + product search | PASS / PASS | $0.003884 | $0.003289 | $+0.000594 (+15.3%) | 6.77s | 13.84s | 9,022 | 13,387 |
| T23 | Return window policy + product price | PASS / PASS | $0.005182 | $0.002939 | $+0.002243 (+43.3%) | 10.55s | 17.59s | 23,142 | 2,937 |
| T24 | Order status + damaged escalation + product price | PASS / PASS | $0.007085 | $0.004648 | $+0.002438 (+34.4%) | 17.42s | 17.52s | 18,863 | 9,123 |
| T25 | Order delivery + eligible return + refund calc | PASS / PASS | $0.007342 | $0.007504 | $-0.000163 (-2.2%) | 15.78s | 17.46s | 13,860 | 9,320 |

---

## Detailed Token Breakdown (With Caching Enabled)

| ID | Model Calls | Input Tokens | Output Tokens | Cache Read Tokens | Cache Write Tokens | Total Tokens | Cost ($) | TTFT (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| T01 | 4 | 0 | 324 | 3,309 | 4,036 | 7,669 | $0.002568 | 5.55s |
| T02 | 5 | 0 | 423 | 5,593 | 3,897 | 9,913 | $0.003677 | 9.08s |
| T03 | 4 | 0 | 329 | 5,799 | 1,575 | 7,703 | $0.001671 | 5.57s |
| T04 | 4 | 0 | 263 | 5,066 | 2,692 | 8,021 | $0.001550 | 8.84s |
| T05 | 7 | 194 | 1,383 | 2,931 | 11,194 | 15,702 | $0.005660 | 14.92s |
| T06 | 9 | 415 | 1,625 | 13,532 | 5,375 | 20,947 | $0.004972 | 16.04s |
| T07 | 6 | 0 | 701 | 6,049 | 4,667 | 11,417 | $0.003708 | 11.55s |
| T08 | 6 | 0 | 744 | 8,795 | 1,999 | 11,538 | $0.002972 | 14.07s |
| T09 | 5 | 0 | 762 | 5,415 | 3,519 | 9,696 | $0.003254 | 11.04s |
| T10 | 6 | 1,044 | 983 | 6,856 | 3,531 | 12,414 | $0.003360 | 17.64s |
| T11 | 6 | 0 | 863 | 7,369 | 3,815 | 12,047 | $0.003375 | 11.44s |
| T12 | 6 | 0 | 823 | 7,845 | 3,198 | 11,866 | $0.003226 | 16.52s |
| T13 | 4 | 0 | 205 | 10,117 | 8,716 | 19,038 | $0.001930 | 14.80s |
| T14 | 4 | 0 | 365 | 4,839 | 12,664 | 17,868 | $0.002607 | 48.54s |
| T15 | 4 | 0 | 157 | 11,909 | 6,977 | 19,043 | $0.002093 | 14.38s |
| T16 | 5 | 0 | 494 | 12,441 | 10,962 | 23,897 | $0.002883 | 22.42s |
| T17 | 3 | 0 | 184 | 3,729 | 2,040 | 5,953 | $0.001753 | 8.98s |
| T18 | 1 | 0 | 117 | 1,344 | 506 | 1,967 | $0.001048 | 2.33s |
| T19 | 1 | 0 | 44 | 1,347 | 500 | 1,891 | $0.000810 | 3.99s |
| T20 | 1 | 0 | 62 | 1,337 | 520 | 1,919 | $0.000882 | 3.12s |
| T21 | 8 | 112 | 950 | 13,624 | 814 | 15,500 | $0.003287 | 33.64s |
| T22 | 6 | 204 | 773 | 9,022 | 13,387 | 23,386 | $0.003289 | 13.84s |
| T23 | 8 | 17 | 641 | 23,142 | 2,937 | 26,737 | $0.002939 | 17.59s |
| T24 | 9 | 338 | 1,196 | 18,863 | 9,123 | 29,520 | $0.004648 | 17.52s |
| T25 | 11 | 716 | 1,863 | 13,860 | 9,320 | 25,759 | $0.007504 | 17.46s |
