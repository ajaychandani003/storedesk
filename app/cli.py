import argparse

from app.agents.router import (
    StreamingTextCallbackHandler,
    create_router,
    run_router,
)
from app.observability import configure_observability, trace_run


def main():
    parser = argparse.ArgumentParser(
        description="StoreDesk Customer Support Assistant"
    )

    parser.add_argument(
        "--session",
        type=str,
        default=None,
        help="Session ID to resume an existing conversation",
    )

    parser.add_argument(
        "--trace",
        action="store_true",
        help="Print full OpenTelemetry trace spans and debug logs in the CLI",
    )

    args = parser.parse_args()
    configure_observability(
        console_traces=args.trace,
        strands_debug=args.trace,
    )

    session_id = args.session

    print("=" * 55)
    print("       StoreDesk - Customer Support Assistant")
    print("       Powered by Strands Agents + Amazon Nova")
    print("=" * 55)

    if session_id:
        print(f"\nSession ID: {session_id}")
        print("Conversation persistence enabled.")

    print("\nType 'exit' or 'quit' to stop.\n")

    stream_handler = StreamingTextCallbackHandler(show_tool_status=True)
    router = create_router(
        session_id=session_id,
        callback_handler=stream_handler,
    )

    while True:
        try:
            user_message = input("Customer: ").strip()

            if not user_message:
                continue

            if user_message.lower() in {"exit", "quit"}:
                print("Goodbye!")
                break

            stream_handler.reset()
            print("\n[StoreDesk Assistant]")

            with trace_run(conversation_id=session_id or "cli") as trace:
                response = run_router(
                    user_message=user_message,
                    session_id=session_id,
                    router=router,
                    quiet=True,
                )
                stream_handler.flush()
                if not stream_handler.printed_any and response:
                    print(response)
                if stream_handler.ttft_seconds is not None:
                    trace.ttft_seconds = stream_handler.ttft_seconds

            print(f"\n[Metrics] {trace.metrics.format_summary()}")

            print("\n" + "-" * 55 + "\n")

        except KeyboardInterrupt:
            print("\nGoodbye!")
            break

        except Exception as error:
            print(f"\nAn error occurred: {error}")
            print("Please try again.\n")


if __name__ == "__main__":
    main()
