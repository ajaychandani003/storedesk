
from app.triage import classify_ticket
from app.agent import run_agent


def main():
    print("=" * 55)
    print("       StoreDesk - Customer Support Assistant")
    print("       Powered by Strands Agents + Amazon Nova Pro")
    print("=" * 55)

    print("\nType 'exit' or 'quit' to stop.\n")

    while True:
        try:
            user_message = input("Customer: ").strip()

            if not user_message:
                continue

            if user_message.lower() in {"exit", "quit"}:
                print("Goodbye!")
                break

            # Step 1: Classify the customer message
            triage = classify_ticket(user_message)

            print("\n[Ticket Classification]")
            print(triage)

            # Step 2: Pass the message and classification to Strands
            response = run_agent(user_message, triage)

            # Step 3: Display the final response
            print("\n[StoreDesk Assistant]")
            print(response)
            print("\n" + "-" * 55 + "\n")

        except KeyboardInterrupt:
            print("\nGoodbye!")
            break

        except Exception as error:
            print(f"\nAn error occurred: {error}")
            print("Please try again.\n")


if __name__ == "__main__":
    main()
