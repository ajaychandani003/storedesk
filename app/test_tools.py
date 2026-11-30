
from pprint import pprint

from app.tools import (
    get_order,
    list_customer_orders,
    check_return_eligibility
)


def main():
    print("\n========== GET ORDER ==========")

    order = get_order("1")
    pprint(order)

    print("\n====== CUSTOMER ORDERS ======")

    # Replace with an email from your customers table.
    customer_orders = list_customer_orders(
        "customer1@example.com"
    )
    pprint(customer_orders)

    print("\n===== RETURN ELIGIBILITY =====")

    eligibility = check_return_eligibility("1")
    pprint(eligibility)


if __name__ == "__main__":
    main()
