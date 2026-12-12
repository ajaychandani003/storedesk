
from pathlib import Path
from strands import Agent, AgentSkills, tool
from strands.models import BedrockModel
from app.prompt_manager import load_product_system_prompt
from strands.tools.mcp import MCPClient
from strands_tools import calculator

from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    MCP_ENDPOINT,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook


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
            callback_handler=None
        )

        result = agent(request)

        return str(result)
