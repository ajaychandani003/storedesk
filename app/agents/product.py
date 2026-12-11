
from pathlib import Path
from strands import Agent, AgentSkills, tool
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient
from strands_tools import calculator

from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    MCP_ENDPOINT,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook


PRODUCT_SYSTEM_PROMPT = """
You are the StoreDesk Product Specialist.

Your responsibility is to handle:
- Searching the product catalogue.
- Finding products by name or category.
- Answering product pricing questions.
- Comparing product prices.
- Performing calculations involving product prices and discounts.

Rules:
1. Use search_products to find product information.
2. Use calculator for mathematical calculations.
3. Always use actual product information returned by the tools.
4. Never invent product names, prices, categories, or availability.
5. If a product cannot be found, clearly explain that.
6. Do not handle order status or customer order history.
7. Do not handle return eligibility or refund requests.
8. Do not answer general store policy questions.
9. If a request is outside your responsibility, explain that
   it should be handled by the appropriate StoreDesk specialist.
10. Valid StoreDesk catalogue categories are ONLY:
    Electronics, Accessories, Furniture, Lifestyle, Fashion,
    Home Appliances, Fitness.
11. Pass the category parameter ONLY when the customer asks for one
    of those category names (e.g. category="Electronics").
12. For specific product names or item types (e.g. "Bluetooth Headphones",
    "Wireless Mouse", "Standing Desk", "Travel Backpack"), ALWAYS pass
    query=... and leave category unset.
13. If a search_products call with category returns empty results,
    immediately retry using query=... instead.
14. Do not assume a category exists; rely on the tool results.
15. When calculating a percentage discount on multiple items, apply
    the discount to the full subtotal — e.g. `(quantity * unit_price) * (1 - discount_rate)` —
    unless the customer explicitly states the discount applies to only one unit.
    Use a single clear calculator expression when possible.

Respond in clear, concise, customer-friendly language.
"""


@tool
def product_specialist(request: str) -> str:
    """
    Handles customer requests about the product catalogue,
    product searches, product categories, product pricing,
    price comparisons, discounts, and price calculations.

    Use this specialist when a customer wants to find or
    compare products or calculate product prices.

    Do not use it for order status, order history,
    return eligibility, refunds, or general store policies.
    """

    model = create_bedrock_model(
        model_id=FAST_MODEL_ID,
        region_name=AWS_REGION,
    )

    with MCPClient(url=MCP_ENDPOINT) as mcp_client:
        available_tools = mcp_client.list_tools_sync()

        allowed_tool_names = {"search_products"}

        product_tools = [
            item for item in available_tools
            if item.tool_name in allowed_tool_names
        ]

        # Add calculator as a separate local Strands tool.
        product_tools.append(calculator.calculator)

        agent = Agent(
            name="product_specialist",
            model=model,
            tools=product_tools,
            system_prompt=PRODUCT_SYSTEM_PROMPT,
            plugins=[
                AgentSkills(
                    skills=str(
                        Path(__file__).resolve().parents[2]
                        / "skills"
                        / "brand-voice"
                    )
                )
            ],
            hooks=[StoreDeskObservabilityHook()],
            callback_handler=None
        )

        result = agent(request)

        return str(result)
