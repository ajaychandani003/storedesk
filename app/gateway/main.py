
import os

from bedrock_agentcore import BedrockAgentCoreApp
from bedrock_agentcore.runtime.context import RequestContext
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient
from strands.tools.mcp import MCPClient, MCPAgentTool
from mcp.client.streamable_http import streamablehttp_client


GATEWAY_URL = (
    "https://sdesk-gateway-afgjdo2nhz.gateway.bedrock-agentcore."
    "ap-southeast-2.amazonaws.com/mcp"
)

AWS_REGION = "ap-southeast-2"
MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    "apac.amazon.nova-pro-v1:0",
)

app = BedrockAgentCoreApp()


@app.entrypoint
def invoke_gateway_agent(
    payload: dict,
    context: RequestContext,
) -> dict:
    prompt = payload.get("prompt")

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("A non-empty prompt is required.")

    # Use the authenticated Runtime request header.
    headers = getattr(context, "request_headers", {}) or {}
    authorization = headers.get("Authorization") or headers.get(
        "authorization"
    )

    if not authorization:
        raise PermissionError("Authentication token is required.")

    model = BedrockModel(
        model_id=MODEL_ID,
         streaming=False,
    )

    # Connect directly to the existing AgentCore Gateway.
    with MCPClient(
        lambda: streamablehttp_client(
            GATEWAY_URL,
            headers={"Authorization": authorization},
        )
    ) as mcp_client:

        gateway_tools = [
                MCPAgentTool(
                    mcp_tool=tool.mcp_tool,
                    mcp_client=tool.mcp_client,
                    name_override=tool.mcp_tool.name.replace("-", "_"),
                )
                for tool in mcp_client.list_tools_sync()
            ]

        agent = Agent(
            name="storedesk_gateway_agent",
            model=model,
            tools=gateway_tools,
            system_prompt="""
You are StoreDesk customer support assistant.

Use the Gateway tools to retrieve customer orders,
search products, and check return eligibility.

Important security rules:
- Always use the Gateway tools for customer-specific data.
- Never invent order or product information.
- Never reveal another customer's information.
- Do not promise refunds, replacements, or cancellations.
- Follow the official StoreDesk returns policy.
- If a tool refuses or cannot find information,
  explain that clearly to the customer.
""",
        )

        result = agent(prompt.strip())

        return {"reply": str(result)}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
