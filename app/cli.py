
import argparse
from app.observability import configure_observability
from app.agents.router import create_router, run_router


def main():
    parser = argparse.ArgumentParser(
        description="StoreDesk Customer Support Assistant"
    )

    parser.add_argument(
        "--session",
        type=str,
        default=None,
        help="Session ID to resume an existing conversation"
    )

    args = parser.parse_args()
    configure_observability()

    session_id = args.session

    print("=" * 55)
    print("       StoreDesk - Customer Support Assistant")
    print("       Powered by Strands Agents + Amazon Nova Pro")
    print("=" * 55)

    if session_id:
        print(f"\nSession ID: {session_id}")
        print("Conversation persistence enabled.")

    print("\nType 'exit' or 'quit' to stop.\n")

    router = create_router(session_id=session_id)

    while True:
        try:
            user_message = input("Customer: ").strip()

            if not user_message:
                continue

            if user_message.lower() in {"exit", "quit"}:
                print("Goodbye!")
                break

            response = run_router(
                user_message=user_message,
                session_id=session_id,
                router=router,
            )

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
