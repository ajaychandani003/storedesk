import os

from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient
from pathlib import Path
from strands_tools import calculator


MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    "apac.amazon.nova-pro-v1:0"
)

AWS_REGION = "ap-southeast-2"

MCP_ENDPOINT = os.getenv(
    "STORE_DESK_MCP_URL",
    "http://127.0.0.1:8000/mcp"
)



SYSTEM_PROMPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "prompts"
    / "system.md"
)

SYSTEM_PROMPT = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def run_agent(user_message: str, include_calculator: bool = True):

    model = BedrockModel(
        model_id=MODEL_ID,
        region_name=AWS_REGION
    )

    with MCPClient(url=MCP_ENDPOINT) as mcp_client:
        mcp_tools = mcp_client.list_tools_sync()

        tools = list(mcp_tools)

        if include_calculator:
            tools.append(calculator.calculator)

        print("\nAvailable tools:")
        for tool in tools:
            print("-", tool.tool_name)

        agent = Agent(
            model=model,
            tools=tools,
            system_prompt=SYSTEM_PROMPT
        )

        result = agent(user_message)
        history = agent.messages.copy()

        return result, history

       

if __name__ == "__main__":
    result, history = run_agent(
        "A customer buys 3 hiking backpacks at $49.99 each. "
        "Apply a 10% discount. What is the final total?"
    )
    print("\nAgent response:")
    print(result)