
from app.agents.orders import orders_specialist


if __name__ == "__main__":

    response = orders_specialist(
        "Please tell me the status and details of order 42."
    )

    print("\nOrders Specialist Response:")
    print(response)
