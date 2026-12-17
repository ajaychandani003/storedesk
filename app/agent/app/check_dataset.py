import json
from pathlib import Path


file_path = Path("tests/tool_choice.jsonl")

test_cases = []

with file_path.open("r", encoding="utf-8") as file:

    for line_number, line in enumerate(file, start=1):

        if not line.strip():
            continue

        try:
            test_case = json.loads(line)
            test_cases.append(test_case)

        except json.JSONDecodeError as error:
            print(f"Invalid JSON on line {line_number}: {error}")
            raise


print("Total test cases:", len(test_cases))

for test_case in test_cases:
    print(
        test_case["id"],
        "=>",
        test_case["expected_tools"]
    )