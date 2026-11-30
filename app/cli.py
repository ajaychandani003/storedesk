
import asyncio
import json
from pathlib import Path

from app.triage import classify_ticket
from app.agent_loop import run_agent


BASE_DIR = Path(__file__).resolve().parent.parent

PROMPT_PATH = BASE_DIR / "prompts" / "system.md"


def load_system_prompt() -> str:
    """Load the StoreDesk system prompt."""

    if not PROMPT_PATH.is_file():
        raise FileNotFoundError(
            f"System prompt not found: {PROMPT_PATH}"
        )

    return PROMPT_PATH.read_text(encoding="utf-8")


async def process_customer_message(
    user_message: str,
    system_prompt: str
):
    """Run triage followed by the MCP-powered agent."""

    print("\nClassifying customer message...")

    triage_result = classify_ticket(user_message)

    triage_data = triage_result.model_dump()

    print("\nTRIAGE RESULT:")
    print(
        json.dumps(
            triage_data,
            indent=2,
            ensure_ascii=False
        )
    )

    response = await run_agent(
        user_message=user_message,
        system_prompt=system_prompt,
        triage=triage_data
    )

    return response


async def main():

    print("=" * 60)
    print("       StoreDesk AI Customer Support")
    print("=" * 60)

    try:
        system_prompt = load_system_prompt()

    except Exception as exc:
        print(f"Unable to load system prompt: {exc}")
        return

    print("\nType 'exit' or 'quit' to stop.")

    while True:

        try:
            user_message = input("\nCustomer: ").strip()

        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if user_message.lower() in ("exit", "quit"):
            print("\nGoodbye!")
            break

        if not user_message:
            continue

        try:
            response = await process_customer_message(
                user_message=user_message,
                system_prompt=system_prompt
            )

            print("\n" + "=" * 60)
            print("STORE DESK")
            print("=" * 60)
            print(response)

        except Exception as exc:
            print("\nApplication error:", str(exc))


if __name__ == "__main__":
    asyncio.run(main())
