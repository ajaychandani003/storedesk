from pathlib import Path

from strands import Agent, AgentSkills, tool
from app.prompt_manager import load_product_system_prompt
from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    call_gateway_tool,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook


def create_product_specialist(authorization: str):
    @tool
    def search_products(
        query: str | None = None,
        limit: int | None = None,
        category: str | None = None,
    ):
        """Search the store product catalogue."""
        args = {}
        if query is not None:
            args["query"] = query
        if limit is not None:
            args["limit"] = limit
        if category is not None:
            args["category"] = category
        return call_gateway_tool(authorization, "search_products", args)

    @tool
    def calculator(expression: str):
        """Evaluate a mathematical arithmetic expression via the StoreDesk Gateway."""
        return call_gateway_tool(
            authorization,
            "calculator",
            {"expression": str(expression)},
        )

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

        agent = Agent(
            name="product_specialist",
            model=model,
            tools=[search_products, calculator],
            system_prompt=load_product_system_prompt(),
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
            callback_handler=None,
        )

        result = agent(request)
        return str(result)

    return product_specialist
