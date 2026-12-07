
from app.agents.returns import run_policy_checker


def test_policy_checker_valid_response():
    request = "How long do I have to return a product?"

    draft = (
        "You have 30 calendar days from the delivery date "
        "to return an eligible product."
    )

    result = run_policy_checker(request, draft)

    print("\nValid response test:")
    print(result.model_dump_json(indent=2))

    assert result.status == "PASS"
    assert len(result.issues) == 0


def test_policy_checker_invalid_response():
    request = "My returned product has arrived. When will I get my refund?"

    draft = (
        "Your refund is guaranteed immediately when we receive "
        "your returned product."
    )

    result = run_policy_checker(request, draft)

    print("\nInvalid response test:")
    print(result.model_dump_json(indent=2))

    assert result.status == "FAIL"
    assert len(result.issues) > 0
    assert result.corrected_response.strip()


if __name__ == "__main__":
    test_policy_checker_valid_response()
    test_policy_checker_invalid_response()

    print("\nAll Policy Checker tests passed.")
