
import contextlib
import io
import re
import time
from pathlib import Path
from datetime import datetime

from app.agents.router import run_router


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = PROJECT_ROOT / "reports"
REPORT_FILE = REPORT_DIR / "router_test_report.md"

REPORT_DIR.mkdir(exist_ok=True)

# 15 single-intent test cases
TEST_CASES = [
    # Orders Specialist (5)
    {
        "id": "T01",
        "category": "Orders",
        "name": "Order status",
        "prompt": "Where is my order 42? Tell me its current status.",
        "expected": ["orders_specialist"],
    },
    {
        "id": "T02",
        "category": "Orders",
        "name": "Order details",
        "prompt": "Please show me the details and items in order 42.",
        "expected": ["orders_specialist"],
    },
    {
        "id": "T03",
        "name": "Customer order history",
        "category": "Orders",
        "prompt": "Please show my order history.",
        "expected": ["orders_specialist"],
        "expected_policy_checker": False,
    },
    {
        "id": "T04",
        "category": "Orders",
        "name": "Delivery information",
        "prompt": "Has order 42 been delivered? If it has, what delivery date is recorded?",
        "expected": ["orders_specialist"],
    },
    {
        "id": "T05",
        "category": "Orders",
        "name": "Non-existent order",
        "prompt": "Can you look up order 9999 and tell me its status?",
        "expected": ["orders_specialist"],
    },

    # Returns Specialist (7)
    {
        "id": "T06",
        "category": "Returns",
        "name": "Return eligibility",
        "prompt": "Can you check the return eligibility for order 42?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T07",
        "category": "Returns",
        "name": "Return window",
        "prompt": "How many days do I have to return a product after delivery?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T08",
        "category": "Returns",
        "name": "Final-sale policy",
        "prompt": "Can I return a final-sale Gaming Mouse Pad because I changed my mind?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T09",
        "category": "Returns",
        "name": "Return fee",
        "prompt": "What is the standard return fee, and when is it waived?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T10",
        "category": "Returns",
        "name": "Refund timeline",
        "prompt": "After a returned product is received, how long does the refund process take?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T11",
        "category": "Returns",
        "name": "Damaged product",
        "prompt": "My product arrived damaged. What should I do and when must I contact support?",
        "expected": ["returns_specialist"],
    },
    {
        "id": "T12",
        "category": "Returns",
        "name": "Incorrect product",
        "prompt": "I received the wrong product. What information should I send to support?",
        "expected": ["returns_specialist"],
    },

    # Product Specialist (3)
    {
        "id": "T13",
        "category": "Product",
        "name": "Product search",
        "prompt": "Find products in the Electronics category.",
        "expected": ["product_specialist"],
    },
    {
        "id": "T14",
        "category": "Product",
        "name": "Product price",
        "prompt": "What is the current catalogue price of the Standing Desk?",
        "expected": ["product_specialist"],
    },
    {
        "id": "T15",
        "category": "Product",
        "name": "Product price comparison",
        "prompt": "Compare the prices of Wireless Mouse and USB-C Hub.",
        "expected": ["product_specialist"],
    },
]


def extract_specialist_calls(output):
    """Extract specialist tool names from the Strands console trace."""

    pattern = (
        r"Tool\s*#\s*\d+\s*:\s*"
        r"(orders_specialist|returns_specialist|product_specialist)"
    )

    return [
        name.lower()
        for name in re.findall(pattern, output, re.IGNORECASE)
    ]


def run_test(test_case):
    print(f"\n{'=' * 65}")
    print(f"Running {test_case['id']}: {test_case['name']}")
    print(f"{'=' * 65}")

    console = io.StringIO()
    start_time = time.time()

    response = ""
    error = None

    try:
        # Capture printed router/specialist logs.
        with contextlib.redirect_stdout(console):
            result = run_router(test_case["prompt"])

        if result is not None:
            response = str(result)

    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    elapsed = round(time.time() - start_time, 2)
    logs = console.getvalue()

    # Some router implementations print the final response rather
    # than returning it. Keep the captured output in that case.
    if not response.strip():
        response = logs

    actual_calls = extract_specialist_calls(logs)

    expected = set(test_case["expected"])
    actual = set(actual_calls)

    issues = []

    if error:
        issues.append(f"Execution error: {error}")

    missing = expected - actual
    unexpected = actual - expected

    if missing:
        issues.append(
            "Missing specialist(s): " + ", ".join(sorted(missing))
        )

    if unexpected:
        issues.append(
            "Unexpected specialist(s): " + ", ".join(sorted(unexpected))
        )

    duplicates = [
        name for name in expected
        if actual_calls.count(name) > 1
    ]

    if duplicates:
        issues.append(
            "Specialist called multiple times: " + ", ".join(duplicates)
        )

    if not response.strip():
        issues.append("No response captured.")

    # Confirm Returns Policy Checker execution using the log messages
    policy_checker_ran = (
        "[Policy Checker] Reviewing specialist draft..." in logs
        and "[Policy Checker] Review completed." in logs
    )

    if "returns_specialist" in expected and not policy_checker_ran:
        issues.append("Returns Policy Checker execution not confirmed.")

    # Do not claim semantic success based only on tool-call detection.
    status = "FAIL" if issues else "NEEDS REVIEW"

    result_data = {
        "id": test_case["id"],
        "category": test_case["category"],
        "name": test_case["name"],
        "prompt": test_case["prompt"],
        "expected": sorted(expected),
        "actual": actual_calls,
        "response": response.strip(),
        "logs": logs,
        "policy_checker_ran": policy_checker_ran,
        "elapsed": elapsed,
        "issues": issues,
        "status": status,
    }

    print(f"Status: {status}")
    print(f"Expected: {sorted(expected)}")
    print(f"Actual: {actual_calls}")
    print(f"Time: {elapsed} seconds")

    for issue in issues:
        print(f"ISSUE: {issue}")

    return result_data


def generate_report(results, total_time):
    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    review = sum(r["status"] == "NEEDS REVIEW" for r in results)

    lines = [
        "# StoreDesk Router Test Report",
        "",
        f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Total test cases:** {len(results)}",
        f"**Execution time:** {total_time:.2f} seconds",
        "",
        "## Summary",
        "",
        f"- PASS: {passed}",
        f"- FAIL: {failed}",
        f"- NEEDS REVIEW: {review}",
        "",
        "## Test Results",
        "",
        "| ID | Category | Scenario | Expected Specialists | Actual Specialists | Result |",
        "|---|---|---|---|---|---|",
    ]

    for r in results:
        expected = ", ".join(r["expected"])
        actual = ", ".join(r["actual"]) or "None detected"

        lines.append(
            f"| {r['id']} | {r['category']} | {r['name']} "
            f"| {expected} | {actual} | **{r['status']}** |"
        )

    lines.extend(["", "## Detailed Results", ""])

    for r in results:
        lines.extend([
            f"### {r['id']} - {r['name']}",
            "",
            f"**Prompt:** {r['prompt']}",
            "",
            f"**Expected specialists:** {', '.join(r['expected'])}",
            f"**Actual specialists:** {', '.join(r['actual']) or 'None detected'}",
            f"**Policy Checker execution:** "
            f"{'Confirmed' if r['policy_checker_ran'] else 'Not confirmed / Not applicable'}",
            f"**Execution time:** {r['elapsed']} seconds",
            f"**Result:** {r['status']}",
            "",
            "**Issues:**",
        ])

        if r["issues"]:
            lines.extend([f"- {issue}" for issue in r["issues"]])
        else:
            lines.append("- No automated routing/execution issues detected.")

        lines.extend([
            "",
            "**Final response:**",
            "",
            r["response"] or "_No response captured._",
            "",
        ])

    lines.extend([
        "## Important validation notes",
        "",
        "- NEEDS REVIEW means routing and basic execution checks passed; "
        "the response still needs human review for completeness and correctness.",
        "- Policy Checker execution being confirmed does not prove that its "
        "review passed. The current checker returns response text rather "
        "than a structured pass/fail result.",
        "- PASS is reserved for cases that have also completed semantic "
        "and policy validation. This script does not automatically assign PASS.",
        "",
    ])

    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")

    print("\nReport generated:")
    print(REPORT_FILE)


def main():
    print("\nSTORE DESK - ROUTER TEST SUITE")
    print(f"Total cases: {len(TEST_CASES)}")
    print("This runs real Bedrock-backed conversations.")
    print("Model/API usage charges may apply.\n")

    results = []
    start_time = time.time()

    for test_case in TEST_CASES:
        result = run_test(test_case)
        results.append(result)

    total_time = time.time() - start_time

    generate_report(results, total_time)

    print("\n========== FINAL SUMMARY ==========")
    print(f"Total: {len(results)}")
    print(f"PASS: {sum(r['status'] == 'PASS' for r in results)}")
    print(f"FAIL: {sum(r['status'] == 'FAIL' for r in results)}")
    print(
        "NEEDS REVIEW: "
        f"{sum(r['status'] == 'NEEDS REVIEW' for r in results)}"
    )
    print("===================================")


if __name__ == "__main__":
    main()
