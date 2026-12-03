from app.agent_mcp import run_agent


def inspect_tool_calls(history):

    print("\n========== MESSAGE HISTORY ==========\n")

    for message in history:

        role = message.get("role")

        print(f"\nRole: {role}")

        for block in message.get("content", []):

            # Check for tool calls
            tool_use = block.get("toolUse") or block.get("tool_use")

            if tool_use:
                print("\nTOOL CALLED")
                print("Tool name:", tool_use.get("name"))
                print("Arguments:", tool_use.get("input"))

            # Check for text
            text = block.get("text")

            if text:
                print("Text:", text)


if __name__ == "__main__":

    question = "Where is order 42?"

    result, history = run_agent(question)

    print("\n========== FINAL RESPONSE ==========\n")
    print(result)

    inspect_tool_calls(history)