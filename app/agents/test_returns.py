
from app.agents.returns import returns_specialist


if __name__ == "__main__":

    test_requests = [
        "Can order 42 be returned?",
        "What is your return window and how long do refunds take?",
        "My product arrived damaged. Do I have to pay the $5 return fee?"
    ]

    for request in test_requests:

        print("\n" + "=" * 70)
        print("Customer request:")
        print(request)

        response = returns_specialist(request)

        print("\nFinal response:")
        print(response)
