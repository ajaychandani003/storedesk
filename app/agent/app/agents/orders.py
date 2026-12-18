from strands import Agent, tool
from app.prompt_manager import load_orders_system_prompt
from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    call_gateway_tool,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook


def create_orders_specialist(authorization: str):
    @tool
    def get_order(order_id: str):
        """Get an order belonging to the authenticated customer."""
        return call_gateway_tool(
            authorization,
            "get_order",
            {"order_id": str(order_id)},
        )

    @tool
    def list_customer_orders():
        """List orders belonging to the authenticated customer."""
        return call_gateway_tool(
            authorization,
            "list_customer_orders",
            {},
        )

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

        system_prompt = (
            load_orders_system_prompt()
            + "\n\nAUTHENTICATION CONTEXT:\n"
            "- The customer is already authenticated via Cognito JWT in this session.\n"
            "- list_customer_orders() automatically scopes orders to the authenticated caller using trusted Gateway context.\n"
            "- When the customer asks for their order history (even if no email is shown or the email was redacted as {EMAIL}), call list_customer_orders() directly without asking them for an email address.\n"
            "- Never repeat raw email addresses in your response."
        )

        agent = Agent(
            name="orders_specialist",
            model=model,
            tools=[get_order, list_customer_orders],
            system_prompt=system_prompt,
            hooks=[StoreDeskObservabilityHook()],
            callback_handler=None,
        )

        result = agent(request)
        return str(result)

    return orders_specialist
