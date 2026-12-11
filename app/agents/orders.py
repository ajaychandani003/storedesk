
from strands import Agent, tool
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    MCP_ENDPOINT,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook



ORDERS_SYSTEM_PROMPT = """
You are the StoreDesk Orders Specialist.

Your responsibility is to handle:
- Checking the status of a specific order.
- Retrieving order details and purchased items.
- Checking order delivery information.
- Retrieving a customer's order history.
- Addressing customer concerns about order delays.

Rules:
1. Use get_order when the customer asks about a specific order.
2. Use list_customer_orders when the customer asks for order history.
3. Use MCP tool results as the source of truth.
4. Never invent order details, delivery dates, or order statuses.
5. Preserve order IDs exactly as supplied by the customer.
6. Do not silently normalize or modify order IDs.
7. If an order cannot be found, explain that clearly.
8. If a delivery estimate is unavailable, explicitly say so.
9. If an order is not delivered, clearly explain its current status.
10. Acknowledge customer frustration or concerns politely.
11. Do not disclose customer names, email addresses, or other
    personal information unless explicitly requested by the customer.
    Focus on order IDs, statuses, timestamps, and ordered items.
12. Do not handle return eligibility questions.
13. Do not handle product catalogue or pricing questions.
14. Do not answer general store policy questions.
15. If the request is outside your responsibility, explain that
    it should be handled by the appropriate StoreDesk specialist.
CUSTOMER ORDER HISTORY:
- Use list_customer_orders only when the customer's email
  address is available from trusted application context.
- Never guess, invent, or assume a customer's email address.
- If the email address is unavailable, ask the customer to
  provide the email associated with their account.
- An email address alone does not establish customer identity.
- Never expose internal reasoning, analysis, or <thinking> tags.
- Return only the final customer-facing response.
Respond in clear, concise, customer-friendly language.
"""



@tool
def orders_specialist(request: str) -> str:
    """
    Handles customer requests about order status, specific order details,
    purchased items, delivery information, and customer order history.

    Use this specialist when a customer wants to check an existing order
    or retrieve their order history.

    Do not use it for return eligibility, product catalogue questions,
    product pricing, or general store policy questions.
    """

    model = create_bedrock_model(
        model_id=FAST_MODEL_ID,
        region_name=AWS_REGION,
    )

    with MCPClient(url=MCP_ENDPOINT) as mcp_client:

        available_tools = mcp_client.list_tools_sync()

        allowed_tool_names = {
            "get_order",
            "list_customer_orders"
        }

        orders_tools = [
            item
            for item in available_tools
            if item.tool_name in allowed_tool_names
        ]

        agent = Agent(
            name="orders_specialist",
            model=model,
            tools=orders_tools,
            system_prompt=ORDERS_SYSTEM_PROMPT,
            hooks=[StoreDeskObservabilityHook()],
            callback_handler=None
        )

        result = agent(request)

        return str(result)
