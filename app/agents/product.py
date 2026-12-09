
from pathlib import Path
from strands import Agent, AgentSkills, tool
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient
from strands_tools import calculator

from app.agent_mcp import AWS_REGION, MODEL_ID, MCP_ENDPOINT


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
10. For category-only searches, pass the category parameter
    directly to search_products. Do not rely on matching the
    category name as a product keyword.
11. For product-name or keyword searches, use the query parameter.
12. When both a keyword and category are provided, use both
    parameters.
- For category-only searches, pass the category argument directly to search_products.
- For product-name or keyword searches, pass the query argument.
- If both a keyword and category are provided, pass both arguments.
- Do not assume a category exists; rely on the tool results.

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

    model = BedrockModel(
        model_id=MODEL_ID,
        region_name=AWS_REGION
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
            callback_handler=None
        )

        result = agent(request)

        return str(result)
