
import json
from pathlib import Path
from collections import defaultdict

from app.triage import classify_ticket


BASE_DIR = Path(__file__).resolve().parent.parent
TEST_FILE = BASE_DIR / "tests" / "triage_cases.jsonl"

FIELDS = [
    "intent",
    "order_id",
    "urgency",
    "sentiment"
]


def load_test_cases():
    cases = []

    with TEST_FILE.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON on line {line_number}: {error}"
                ) from error

    return cases


def main():
    cases = load_test_cases()

    if not cases:
        print("No test cases found.")
        return

    correct = defaultdict(int)
    mistakes = defaultdict(list)
    total = len(cases)

    print(f"Running {total} triage test cases...\n")

    for index, case in enumerate(cases, start=1):
        ticket_id = case["id"]
        message = case["message"]
        expected = case["expected"]

        print(f"[{index}/{total}] Testing {ticket_id}")

        try:
            predicted = classify_ticket(message).model_dump()

            for field in FIELDS:
                expected_value = expected[field]
                predicted_value = predicted[field]

                if predicted_value == expected_value:
                    correct[field] += 1
                else:
                    mistakes[field].append({
                        "id": ticket_id,
                        "expected": expected_value,
                        "predicted": predicted_value,
                        "message": message
                    })

        except Exception as error:
            print(f"ERROR: {error}")

            # A failed request or validation counts as incorrect
            # for every field in this evaluation.
            for field in FIELDS:
                mistakes[field].append({
                    "id": ticket_id,
                    "expected": expected[field],
                    "predicted": "ERROR",
                    "message": message
                })

    print("\n" + "=" * 55)
    print("TRIAGE ACCURACY REPORT")
    print("=" * 55)

    for field in FIELDS:
        accuracy = (correct[field] / total) * 100

        print(
            f"{field:12} "
            f"{correct[field]:2}/{total} "
            f"({accuracy:.2f}%)"
        )

    total_correct = sum(correct.values())
    total_predictions = total * len(FIELDS)

    overall_accuracy = (
        total_correct / total_predictions
    ) * 100

    print("-" * 55)
    print(f"Overall accuracy: {overall_accuracy:.2f}%")

    print("\nMISTAKES")
    print("=" * 55)

    for field in FIELDS:
        print(f"\n{field.upper()}")

        if not mistakes[field]:
            print("No mistakes.")
            continue

        for mistake in mistakes[field]:
            print(
                f"{mistake['id']}: "
                f"Expected={mistake['expected']}, "
                f"Predicted={mistake['predicted']}"
            )
            print(f"Message: {mistake['message']}")


if __name__ == "__main__":
    main()
