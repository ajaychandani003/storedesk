import os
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
    Create a BedrockModel with cross-region profile ID and optional Strands prompt caching.

    - For Anthropic Claude models, sets CacheConfig(strategy="auto", tools_ttl=True) to place
      cache checkpoints after tool definitions, system prompt, and durable messages.
    - For Amazon Nova models, sets CacheConfig(strategy="auto") to place the cache checkpoint
      after the system prompt (which covers the tool definitions + system prompt prefix without
      emitting tool-level cachePoint warnings, as Nova rejects cachePoint inside toolConfig).
    """
    caching = is_prompt_caching_enabled() if enable_caching is None else enable_caching
    if not caching:
        return BedrockModel(model_id=model_id, region_name=region_name)

    if "anthropic" in model_id.lower():
        cache_config = CacheConfig(strategy="auto", tools_ttl=True)
    else:
        cache_config = CacheConfig(strategy="auto")

    return BedrockModel(
        model_id=model_id,
        region_name=region_name,
        cache_config=cache_config,
    )

MCP_ENDPOINT = os.getenv(
    "STORE_DESK_MCP_URL",
    "http://127.0.0.1:8000/mcp"
)



SYSTEM_PROMPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "prompts"
    / "system.md"
)

SYSTEM_PROMPT = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def run_agent(user_message: str, include_calculator: bool = True):

    model = BedrockModel(
        model_id=MODEL_ID,
        region_name=AWS_REGION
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