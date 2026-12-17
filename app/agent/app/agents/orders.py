from strands import Agent, tool
from app.prompt_manager import load_orders_system_prompt
from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    create_bedrock_model,
    gateway_mcp_client,
    get_gateway_tools,
)
from app.observability import StoreDeskObservabilityHook


def create_orders_specialist(authorization: str):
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

        with gateway_mcp_client(authorization) as mcp_client:
            available_tools = get_gateway_tools(mcp_client)

            allowed_tool_names = {
                "get_order",
                "list_customer_orders",
            }

            orders_tools = [
                item for item in available_tools
                if item.tool_name in allowed_tool_names
            ]

            agent = Agent(
                name="orders_specialist",
                model=model,
                tools=orders_tools,
                system_prompt=load_orders_system_prompt(),
                hooks=[StoreDeskObservabilityHook()],
                callback_handler=None,
            )

            result = agent(request)
            return str(result)

    return orders_specialist
