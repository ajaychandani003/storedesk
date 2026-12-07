
from app.agents.product import product_specialist


if __name__ == "__main__":

    test_requests = [
        "Find wireless mouse products and tell me their prices.",
        "What is the price of the Standing Desk?",
        "Calculate the total for 3 products costing $49.99 each "
        "with a 10% discount."
    ]

    for request in test_requests:

        print("\n" + "=" * 70)
        print("Customer request:")
        print(request)

        response = product_specialist(request)

        print("\nFinal response:")
        print(response)
cl