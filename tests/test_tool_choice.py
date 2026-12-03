
import argparse
import json
from pathlib import Path

from app.agent_mcp import run_agent


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASET_FILE = PROJECT_ROOT / "tests" / "tool_choice.jsonl"
REPORTS_DIR = PROJECT_ROOT / "reports"


def load_test_cases():
    """Load test cases from the JSONL dataset."""

    test_cases = []

    with DATASET_FILE.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                test_cases.append(json.loads(line))

    return test_cases


def extract_tool_calls(history):
    """Extract tool names and arguments from Strands message history."""

    tool_calls = []

    for message in history:

        if message.get("role") != "assistant":
            continue

        for block in message.get("content", []):

            tool_use = block.get("toolUse") or block.get("tool_use")

            if not tool_use:
                continue

            tool_calls.append({
                "name": tool_use.get("name"),
                "arguments": tool_use.get("input", {})
            })

    return tool_calls


def evaluate_test_case(test_case, phase):

    message = test_case["message"]
    expected_tools = set(test_case["expected_tools"])

    print("\n" + "=" * 60)
    print(f"Test: {test_case['id']}")
    print(f"Customer: {message}")
    print(f"Expected tools: {sorted(expected_tools)}")

    result, history = run_agent(
        message,
        include_calculator=(phase == "after")
    )

    tool_calls = extract_tool_calls(history)

    actual_tools = {
        call["name"]
        for call in tool_calls
    }

    passed = actual_tools == expected_tools

    print(f"Actual tools:   {sorted(actual_tools)}")
    print(f"Result:         {'PASS' if passed else 'FAIL'}")

    return {
        "id": test_case["id"],
        "message": message,
        "expected_tools": sorted(expected_tools),
        "actual_tools": sorted(actual_tools),
        "tool_calls": tool_calls,
        "passed": passed,
        "response": str(result)
    }


def write_json_report(results, phase):

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    report_file = REPORTS_DIR / f"tool-choice-{phase}.json"

    passed = sum(item["passed"] for item in results)
    total = len(results)

    accuracy = (passed / total * 100) if total else 0

    report = {
        "phase": phase,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "accuracy": round(accuracy, 2),
        "results": results
    }

    with report_file.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print(f"\nReport saved: {report_file}")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--phase",
        choices=["before", "after"],
        default="before"
    )

    args = parser.parse_args()

    test_cases = load_test_cases()

    

    print(f"\nEvaluation phase: {args.phase}")
    print(f"Total test cases: {len(test_cases)}")

    results = []

    for test_case in test_cases:

        try:
            result = evaluate_test_case(test_case, args.phase)
            results.append(result)

        except Exception as error:
            print(f"ERROR in {test_case['id']}: {error}")

            results.append({
                "id": test_case["id"],
                "message": test_case["message"],
                "expected_tools": test_case["expected_tools"],
                "actual_tools": [],
                "tool_calls": [],
                "passed": False,
                "error": str(error)
            })

    passed = sum(item["passed"] for item in results)
    total = len(results)

    accuracy = (passed / total * 100) if total else 0

    print("\n" + "=" * 60)
    print("EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Total tests: {total}")
    print(f"Passed:      {passed}")
    print(f"Failed:      {total - passed}")
    print(f"Accuracy:    {accuracy:.2f}%")

    write_json_report(results, args.phase)


if __name__ == "__main__":
    main()
