from pathlib import Path

from strands import Agent, AgentSkills, tool
from app.prompt_manager import load_product_system_prompt
from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    create_bedrock_model,
    gateway_mcp_client,
    get_gateway_tools,
)
from strands_tools import calculator
from app.observability import StoreDeskObservabilityHook


def create_product_specialist(authorization: str):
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

        with gateway_mcp_client(authorization) as mcp_client:
            available_tools = get_gateway_tools(mcp_client)

            allowed_tool_names = {"search_products"}
            product_tools = [
                item for item in available_tools
                if item.tool_name in allowed_tool_names
            ]

            product_tools.append(calculator.calculator)

            agent = Agent(
                name="product_specialist",
                model=model,
                tools=product_tools,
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
