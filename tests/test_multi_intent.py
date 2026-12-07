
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
REPORT_FILE = REPORT_DIR / "multi_intent_test_report.md"

REPORT_DIR.mkdir(exist_ok=True)


# Multi-intent test cases
TEST_CASES = [
    {
        "id": "M01",
        "category": "Orders + Returns",
        "name": "Order status and return eligibility",
        "prompt": "What is the current status of order 42, and can I return it?",
        "expected": ["orders_specialist", "returns_specialist"],
    },
    {
        "id": "M02",
        "category": "Orders + Product",
        "name": "Order details and product search",
        "prompt": "Show me the details of order 42 and find wireless headphones.",
        "expected": ["orders_specialist", "product_specialist"],
    },
    {
        "id": "M03",
        "category": "Returns + Product",
        "name": "Return policy and product price",
        "prompt": "What is your return policy, and how much does the Wireless Mouse cost?",
        "expected": ["returns_specialist", "product_specialist"],
    },
    {
        "id": "M04",
        "category": "Orders + Returns + Product",
        "name": "All three specialists",
        "prompt": (
            "Check the status of order 42, explain whether it is eligible "
            "for return, and find the price of the Wireless Mouse."
        ),
        "expected": [
            "orders_specialist",
            "returns_specialist",
            "product_specialist",
        ],
    },
    {
        "id": "M05",
        "category": "Orders",
        "name": "Multiple order questions",
        "prompt": (
            "Tell me the status of order 42 and order 43. "
            "Also tell me whether order 42 has been delivered."
        ),
        "expected": ["orders_specialist"],
    },
    {
        "id": "M06",
        "category": "Returns",
        "name": "Return eligibility and refund timeline",
        "prompt": (
            "Can I return order 42? Also, how long does the refund "
            "process take after the returned product passes inspection?"
        ),
        "expected": ["returns_specialist"],
    },
    {
        "id": "M07",
        "category": "Product",
        "name": "Product comparison and calculation",
        "prompt": (
            "Compare the Wireless Mouse and USB-C Hub. "
            "Which one is cheaper, and what is the price difference?"
        ),
        "expected": ["product_specialist"],
    },
    {
        "id": "M08",
        "category": "Orders + Returns",
        "name": "Non-existent order and return request",
        "prompt": (
            "Check the status of order 9999 and tell me whether "
            "I can return it."
        ),
        "expected": ["orders_specialist", "returns_specialist"],
    },
]


def extract_specialist_calls(output):
    """Extract specialist tool names from Strands console traces."""

    pattern = (
        r"Tool\s*#\s*\d+\s*:\s*"
        r"(orders_specialist|returns_specialist|product_specialist)"
    )

    return [
        name.lower()
        for name in re.findall(pattern, output, re.IGNORECASE)
    ]


def run_test(test_case):
    print(f"\n{'=' * 70}")
    print(f"Running {test_case['id']}: {test_case['name']}")
    print(f"{'=' * 70}")

    console = io.StringIO()
    start_time = time.time()

    response = ""
    error = None

    try:
        with contextlib.redirect_stdout(console):
            result = run_router(test_case["prompt"])

        if result is not None:
            response = str(result)

    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    elapsed = round(time.time() - start_time, 2)
    logs = console.getvalue()

    if error or "returns_specialist" in test_case["expected"]:
        print("\n========== DEBUG LOGS ==========")
        print(logs)
        print("========== END DEBUG LOGS ==========\n")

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

   

    if not response.strip():
        issues.append("No response captured.")

    # Confirm Policy Checker execution for return-related tests.
    policy_checker_ran = (
        "[Policy Checker] Reviewing specialist draft..." in logs
        and "[Policy Checker] Review completed." in logs
    )

    if "returns_specialist" in expected and not policy_checker_ran:
        issues.append("Returns Policy Checker execution not confirmed.")

    # Tool routing is not sufficient to prove answer correctness.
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
    print(f"Policy Checker: {policy_checker_ran}")
    print(f"Time: {elapsed} seconds")

    for issue in issues:
        print(f"ISSUE: {issue}")

    return result_data


def generate_report(results, total_time):
    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    review = sum(r["status"] == "NEEDS REVIEW" for r in results)

    lines = [
        "# StoreDesk Multi-Intent Test Report",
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
        "| ID | Scenario | Expected Specialists | Actual Specialists | Policy Checker | Result |",
        "|---|---|---|---|---|---|",
    ]

    for r in results:
        expected = ", ".join(r["expected"])
        actual = ", ".join(r["actual"]) or "None detected"
        policy = "Confirmed" if r["policy_checker_ran"] else "N/A / Not confirmed"

        lines.append(
            f"| {r['id']} | {r['name']} | {expected} "
            f"| {actual} | {policy} | **{r['status']}** |"
        )

    lines.extend(["", "## Detailed Results", ""])

    for r in results:
        lines.extend([
            f"### {r['id']} - {r['name']}",
            "",
            f"**Category:** {r['category']}",
            f"**Prompt:** {r['prompt']}",
            "",
            f"**Expected specialists:** {', '.join(r['expected'])}",
            f"**Actual specialists:** {', '.join(r['actual']) or 'None detected'}",
            f"**Policy Checker:** {'Confirmed' if r['policy_checker_ran'] else 'Not confirmed / Not applicable'}",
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
        "## Validation notes",
        "",
        "- PASS is reserved for tests with semantic and policy validation.",
        "- NEEDS REVIEW means routing and basic execution checks passed.",
        "- FAIL indicates an execution or automated routing check failed.",
        "- Policy Checker execution confirmation does not prove its structured result was PASS.",
        "- Actual specialist calls are extracted from console logs.",
        "",
    ])

    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")

    print("\nReport generated:")
    print(REPORT_FILE)


def main():
    print("\nSTORE DESK - MULTI-INTENT TEST SUITE")
    print(f"Total cases: {len(TEST_CASES)}")
    print("This runs real Bedrock-backed conversations.")
    print("Model/API usage charges may apply.\n")

    results = []
    start_time = time.time()

    for test_case in TEST_CASES:
        results.append(run_test(test_case))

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
