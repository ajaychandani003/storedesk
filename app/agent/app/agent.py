import asyncio
import json
import re
from pathlib import Path

from strands import Agent, tool
from strands.models import BedrockModel

from app.tools import (
    get_order as db_get_order,
    list_customer_orders as db_list_customer_orders,
    search_products as db_search_products,
    check_return_eligibility as db_check_return_eligibility,
)


# --------------------------------------------------
# Configuration
# --------------------------------------------------

AWS_REGION = "ap-south-1"
MODEL_ID = "apac.amazon.nova-pro-v1:0"

if not MODEL_ID:
    raise RuntimeError(
        "STORE_DESK_MODEL_ID environment variable is not configured."
    )

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SYSTEM_PROMPT_PATH = PROJECT_ROOT / "prompts" / "system.md"

SYSTEM_PROMPT = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


# --------------------------------------------------
# StoreDesk tools
# --------------------------------------------------

@tool
def get_order(order_id: str) -> dict:
    """
    Retrieve an order using its order ID.

    Args:
        order_id: The numeric ID of the order to retrieve.

    Returns:
        Order details, customer details, and purchased items,
        or a not-found message.
    """
    result = db_get_order(order_id)

    if result is None:
        return {"found": False, "message": "Order not found."}

    return result


@tool
def list_customer_orders(email: str) -> list:
    """
    Retrieve orders associated with a customer's email address.

    Args:
        email: Customer email address used to search order history.

    Returns:
        A list of matching orders.
    """
    return db_list_customer_orders(email)


@tool
def search_products(
    query: str,
    limit: int = 10,
    category: str | None = None,
) -> list:
    """
    Search the product catalogue by product name or category.

    Args:
        query: Search phrase or product name.
        limit: Maximum number of products to return.
        category: Optional product category filter.

    Returns:
        Matching products with their available product information.
    """
    return db_search_products(
        query=query,
        limit=limit,
        category=category,
    )


@tool
def check_return_eligibility(order_id: str) -> dict:
    """
    Check preliminary return eligibility for an order.

    Args:
        order_id: The numeric ID of the order to check.

    Returns:
        Preliminary return eligibility details.
        This does not approve or initiate a return.
    """
    return db_check_return_eligibility(order_id)


# --------------------------------------------------
# Bedrock model
# --------------------------------------------------

bedrock_model = BedrockModel(
    model_id=MODEL_ID,
    region_name=AWS_REGION,
    temperature=0.2,
)


# --------------------------------------------------
# Strands Agent
# --------------------------------------------------

agent = Agent(
    model=bedrock_model,
    system_prompt=SYSTEM_PROMPT,
    tools=[
        get_order,
        list_customer_orders,
        search_products,
        check_return_eligibility,
    ],
    callback_handler=None,
)





async def _run_agent_with_trace(message: str) -> str:
    print("\n[AGENT] Starting invocation...")

    final_result = None
    seen_tool_ids = set()

    async for event in agent.stream_async(message):

        # 1. Detect tool usage
        current_tool = event.get("current_tool_use")

        if current_tool:
            tool_name = current_tool.get("name")
            tool_id = current_tool.get("toolUseId")

            if tool_name and tool_id not in seen_tool_ids:
                seen_tool_ids.add(tool_id)

                print("\n[TOOL CALL]")
                print(f"Tool: {tool_name}")
                print("Arguments:")
                print(
                    json.dumps(
                        current_tool.get("input", {}),
                        indent=4,
                        default=str,
                    )
                )

        # 2. Capture completed tool results from the conversation
        message_event = event.get("message")

        if message_event and message_event.get("role") == "user":
            for block in message_event.get("content", []):
                tool_result = block.get("toolResult")

                if tool_result:
                    print("\n[TOOL RESULT]")
                    print(
                        json.dumps(
                            tool_result,
                            indent=4,
                            default=str,
                        )
                    )

        # 3. Capture the final AgentResult
        if "result" in event:
            final_result = event["result"]

    print("\n[AGENT] Invocation completed.")

    if final_result is None:
        raise RuntimeError("Strands did not return a final result.")

    content = final_result.message.get("content", [])

    response = "\n".join(
        block["text"]
        for block in content
        if "text" in block
    )

    response = re.sub(
        r"<thinking>.*?</thinking>",
        "",
        response,
        flags=re.DOTALL | re.IGNORECASE,
    )

    return response.strip()


def run_agent(user_message: str, triage: dict | None = None) -> str:
    message = user_message

    if triage:
        message = (
            f"Ticket classification (context only): {triage}\n\n"
            f"Original customer message:\n{user_message}"
        )

    return asyncio.run(_run_agent_with_trace(message))
