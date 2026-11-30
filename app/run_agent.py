
from pathlib import Path

from app.agent_loop import run_agent


BASE_DIR = Path(__file__).resolve().parent.parent

# Load the StoreDesk system prompt.
prompt_path = BASE_DIR / "prompts" / "system.md"

system_prompt = prompt_path.read_text(encoding="utf-8")


print("=== StoreDesk AI Support Agent ===")

while True:

    user_message = input("\nCustomer: ").strip()

    if user_message.lower() in ("exit", "quit"):
        print("Goodbye!")
        break

    if not user_message:
        continue

    try:
        response = run_agent(
            user_message=user_message,
            system_prompt=system_prompt
        )

        print("\nStoreDesk:", response)

    except Exception as exc:
        print("\nApplication error:", exc)
