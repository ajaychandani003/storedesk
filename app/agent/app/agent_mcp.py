import os
import re
from pathlib import Path

from strands import Agent
from strands.models import BedrockModel
from strands.models.bedrock import CacheConfig
from strands.tools.mcp import MCPClient
from strands_tools import calculator


# Cross-region inference profile IDs (Amazon Nova Pro + Nova Lite in APAC).
PRIMARY_MODEL_ID = os.getenv(
    "STORE_DESK_PRIMARY_MODEL_ID",
    "apac.amazon.nova-pro-v1:0",
)

FAST_MODEL_ID = os.getenv(
    "STORE_DESK_FAST_MODEL_ID",
    "apac.amazon.nova-lite-v1:0",
)

MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    PRIMARY_MODEL_ID,
)

AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")


def _normalize_guardrail_version(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = re.sub(r"^version\s+", "", raw.strip(), flags=re.IGNORECASE)
    return cleaned or None


GUARDRAIL_ID = os.getenv("STORE_DESK_GUARDRAIL_ID", "gn3ctfl54vpd").strip() or None
GUARDRAIL_VERSION = _normalize_guardrail_version(
    os.getenv("STORE_DESK_GUARDRAIL_VERSION", "3")
)
GUARDRAIL_TRACE = os.getenv("STORE_DESK_GUARDRAIL_TRACE", "enabled").strip() or "enabled"


def get_guardrail_kwargs() -> dict[str, str]:
    """Return Strands BedrockModel guardrail kwargs when guardrail ID and version are set."""
    if GUARDRAIL_ID and GUARDRAIL_VERSION:
        return {
            "guardrail_id": GUARDRAIL_ID,
            "guardrail_version": GUARDRAIL_VERSION,
            "guardrail_trace": GUARDRAIL_TRACE,
        }
    return {}


def is_prompt_caching_enabled() -> bool:
    """Return whether Bedrock prompt caching is enabled via STORE_DESK_PROMPT_CACHING."""
    raw = os.getenv("STORE_DESK_PROMPT_CACHING", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def create_bedrock_model(
    model_id: str = PRIMARY_MODEL_ID,
    region_name: str = AWS_REGION,
    enable_caching: bool | None = None,
) -> BedrockModel:
    """
    Create a BedrockModel with cross-region profile ID, optional prompt caching,
    and configured Bedrock Guardrails.

    - For Anthropic Claude models, sets CacheConfig(strategy="auto", tools_ttl=True) to place
      cache checkpoints after tool definitions, system prompt, and durable messages.
    - For Amazon Nova models, sets CacheConfig(strategy="auto") to place the cache checkpoint
      after the system prompt (which covers the tool definitions + system prompt prefix without
      emitting tool-level cachePoint warnings, as Nova rejects cachePoint inside toolConfig).
    """
    guardrail_options = get_guardrail_kwargs()
    caching = is_prompt_caching_enabled() if enable_caching is None else enable_caching
    if not caching:
        return BedrockModel(
            model_id=model_id,
            region_name=region_name,
            **guardrail_options,
        )

    if "anthropic" in model_id.lower():
        cache_config = CacheConfig(strategy="auto", tools_ttl=True)
    else:
        cache_config = CacheConfig(strategy="auto")

    return BedrockModel(
        model_id=model_id,
        region_name=region_name,
        cache_config=cache_config,
        **guardrail_options,
    )


MCP_ENDPOINT = os.getenv(
    "STORE_DESK_MCP_URL",
    "http://127.0.0.1:8000/mcp"
)

guardrail_kwargs = get_guardrail_kwargs()

SYSTEM_PROMPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "prompts"
    / "system.md"
)

SYSTEM_PROMPT = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def run_agent(user_message: str, include_calculator: bool = True):

    model = create_bedrock_model(
        model_id=MODEL_ID,
        region_name=AWS_REGION,
    )

    with MCPClient(url=MCP_ENDPOINT) as mcp_client:
        mcp_tools = mcp_client.list_tools_sync()

        tools = list(mcp_tools)

        if include_calculator:
            tools.append(calculator.calculator)

        print("\nAvailable tools:")
        for tool in tools:
            print("-", tool.tool_name)

        agent = Agent(
            model=model,
            tools=tools,
            system_prompt=SYSTEM_PROMPT
        )

        result = agent(user_message)
        history = agent.messages.copy()

        return result, history

       

if __name__ == "__main__":
    result, history = run_agent(
        "A customer buys 3 hiking backpacks at $49.99 each. "
        "Apply a 10% discount. What is the final total?"
    )
    print("\nAgent response:")
    print(result)


import json
from contextlib import contextmanager
import httpx
from mcp.client.streamable_http import streamablehttp_client
from strands.tools.mcp import MCPClient, MCPAgentTool

GATEWAY_URL = (
    "https://sdesk-gateway-afgjdo2nhz.gateway.bedrock-agentcore."
    "ap-southeast-2.amazonaws.com/mcp"
)
GATEWAY_TOOL_PREFIX = "sdesk-tools___"
_gateway_http_client = httpx.Client(timeout=30.0)


def call_gateway_tool(
    authorization: str,
    tool_name: str,
    arguments: dict | None = None,
):
    """Invoke a Gateway MCP tool directly via JSON-RPC over HTTP, avoiding session/tools-list overhead."""
    if not authorization:
        raise PermissionError("Gateway authorization is required.")

    qualified_name = (
        tool_name
        if "___" in tool_name
        else f"{GATEWAY_TOOL_PREFIX}{tool_name}"
    )
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": qualified_name,
            "arguments": arguments or {},
        },
    }
    response = _gateway_http_client.post(
        GATEWAY_URL,
        json=payload,
        headers={
            "Authorization": authorization,
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise RuntimeError(f"Gateway MCP error: {data['error']}")

    result = data.get("result", {})
    if result.get("isError"):
        raise RuntimeError(f"Gateway tool error: {result}")

    content = result.get("content", [])
    text_parts = [
        item.get("text", "")
        for item in content
        if isinstance(item, dict) and item.get("type") == "text"
    ]
    raw_text = "\n".join(part for part in text_parts if part).strip()
    if not raw_text:
        return result
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return raw_text


@contextmanager
def gateway_mcp_client(authorization: str):
    if not authorization:
        raise PermissionError("Gateway authorization is required.")

    with MCPClient(
        lambda: streamablehttp_client(
            GATEWAY_URL,
            headers={"Authorization": authorization},
        )
    ) as client:
        yield client

def get_gateway_tools(client):
    return [
        MCPAgentTool(
            mcp_tool=item.mcp_tool,
            mcp_client=item.mcp_client,
            name_override=item.mcp_tool.name.split("___", 1)[-1].replace("-", "_"),
        )
        for item in client.list_tools_sync()
    ]

