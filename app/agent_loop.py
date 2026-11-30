
import json
import os
import re

import boto3
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


# --------------------------------------------------
# Configuration
# --------------------------------------------------

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    "apac.amazon.nova-pro-v1:0"
)

MCP_ENDPOINT = os.getenv(
    "STORE_DESK_MCP_URL",
    "http://127.0.0.1:8000/mcp"
)

MAX_ITERATIONS = 6

bedrock = boto3.client(
    "bedrock-runtime",
    region_name=AWS_REGION
)


# --------------------------------------------------
# Customer-facing response cleanup
# --------------------------------------------------

def clean_customer_response(text: str) -> str:
    """Remove reasoning-style tags from customer-facing output."""

    text = re.sub(
        r"<thinking>.*?</thinking>",
        "",
        text,
        flags=re.DOTALL | re.IGNORECASE
    )

    text = re.sub(
        r"</?thinking>",
        "",
        text,
        flags=re.IGNORECASE
    )

    return text.strip()


# --------------------------------------------------
# MCP -> Bedrock tool configuration
# --------------------------------------------------

def build_bedrock_tool_config(mcp_tools):
    """
    Convert MCP tool definitions into Bedrock Converse tool format.
    MCP remains the source of truth for tool names and schemas.
    """

    bedrock_tools = []

    for tool in mcp_tools:
        input_schema = tool.inputSchema or {
            "type": "object",
            "properties": {}
        }

        bedrock_tools.append({
            "toolSpec": {
                "name": tool.name,
                "description": (
                    tool.description
                    or f"Execute the {tool.name} operation."
                ),
                "inputSchema": {
                    "json": input_schema
                }
            }
        })

    if not bedrock_tools:
        raise RuntimeError("The MCP server did not expose any tools.")

    return {"tools": bedrock_tools}


# --------------------------------------------------
# MCP result -> Bedrock tool result
# --------------------------------------------------

def to_bedrock_json(value):
    """Bedrock tool-result JSON content must be an object."""

    if isinstance(value, dict):
        return value

    return {"result": value}

def convert_mcp_result(result):
    """
    Convert an MCP CallToolResult into Bedrock-compatible content.

    Prefer structuredContent when available. Otherwise, try to
    parse text content as JSON.
    """

    if getattr(result, "isError", False):
        return {
            "content": [{
                "text": (
                    "The tool operation failed. "
                    "Do not expose internal error details to the customer. "
                    "Explain that the information is temporarily unavailable."
                )
            }],
            "status": "error"
        }

    structured_content = getattr(
        result,
        "structuredContent",
        None
    )

    if structured_content is not None:
        return {
            "content": [{
                "json": to_bedrock_json(structured_content)
            }]
        }

    text_parts = []

    for block in getattr(result, "content", []):
        if getattr(block, "type", None) == "text":
            text_parts.append(block.text)

    combined_text = "\n".join(text_parts).strip()

    if not combined_text:
        return {
            "content": [{"text": "The tool returned no data."}]
        }

    # Some MCP tools return JSON serialized as text.
    try:
        parsed_data = json.loads(combined_text)

        return {
            "content": [{
                "json": to_bedrock_json(parsed_data)
            }]
        }

    except json.JSONDecodeError:
        return {
                "content": [{"text": combined_text}]
        }


# --------------------------------------------------
# Triage context
# --------------------------------------------------

def build_agent_message(user_message: str, triage: dict | None):
    """
    Include triage as structured context without replacing
    the original customer message.
    """

    if triage is None:
        return user_message

    triage_json = json.dumps(
        triage,
        ensure_ascii=False,
        indent=2
    )

    return f"""
Customer message:

{user_message}

<triage>
{triage_json}
</triage>

Use the triage information as a routing hint.
The original customer message remains the source of truth.
Verify order-specific information using MCP tools.
Do not assume that a predicted order ID or intent is correct.
"""


# --------------------------------------------------
# Agent loop
# --------------------------------------------------
async def read_mcp_resource(session, resource_uri: str) -> str:
    """Read an MCP resource and return its text content."""

    result = await session.read_resource(resource_uri)

    text_parts = []

    for content in result.contents:
        if hasattr(content, "text"):
            text_parts.append(content.text)

    return "\n".join(text_parts)

    
async def run_agent(
    user_message: str,
    system_prompt: str | None = None,
    triage: dict | None = None
):
    """
    Run the Bedrock agent using tools discovered from the
    StoreDesk MCP server over Streamable HTTP.
    """

    print("\n" + "=" * 60)
    print("CUSTOMER MESSAGE")
    print("=" * 60)
    print(user_message)

    agent_message = build_agent_message(
        user_message=user_message,
        triage=triage
    )

    messages = [
        {
            "role": "user",
            "content": [{"text": agent_message}]
        }
    ]

    # Connect to the MCP server.
    async with streamablehttp_client(MCP_ENDPOINT) as (
        read_stream,
        write_stream,
        get_session_id
    ):

        async with ClientSession(
            read_stream,
            write_stream
        ) as session:

            await session.initialize()

            print("\nConnected to StoreDesk MCP server.")

            # Discover tools dynamically.
            mcp_tool_result = await session.list_tools()

            mcp_tools = mcp_tool_result.tools


            # Discover MCP resources dynamically.
            mcp_resource_result = await session.list_resources()

            mcp_resources = mcp_resource_result.resources

            print("\nDISCOVERED MCP RESOURCES:")

            for resource in mcp_resources:
                print(f"- {resource.name}: {resource.uri}")

            print("\nDISCOVERED MCP TOOLS:")

            for tool in mcp_tools:
                print(f"- {tool.name}")

            tool_config = build_bedrock_tool_config(
                mcp_tools
            )

            converse_args = {
                "modelId": MODEL_ID,
                "messages": messages,
                "toolConfig": tool_config,
                "inferenceConfig": {
                    "temperature": 0,
                    "maxTokens": 1000
                }
            }

            if system_prompt:
                converse_args["system"] = [
                    {"text": system_prompt}
                ]

            # Agent iteration loop.
            for iteration in range(MAX_ITERATIONS):

                print("\n" + "-" * 60)
                print(f"AGENT ITERATION: {iteration + 1}")
                print("-" * 60)

                response = bedrock.converse(**converse_args)

                stop_reason = response.get("stopReason")
                assistant_message = response["output"]["message"]

                print(f"MODEL STOP REASON: {stop_reason}")

                # Preserve the full assistant message.
                messages.append(assistant_message)

                # Model has completed its response.
                if stop_reason == "end_turn":

                    final_response = [
                        block["text"]
                        for block in assistant_message.get("content", [])
                        if "text" in block
                    ]

                    answer = "\n".join(final_response)

                    answer = clean_customer_response(answer)

                    print("\nFINAL MODEL RESPONSE:")
                    print(answer)
                    print("=" * 60)

                    return answer

                # Model wants to call MCP tools.
                if stop_reason == "tool_use":

                    tool_results = []

                    for block in assistant_message.get("content", []):

                        if "toolUse" not in block:
                            continue

                        tool_use = block["toolUse"]

                        tool_name = tool_use["name"]
                        tool_input = tool_use["input"]
                        tool_use_id = tool_use["toolUseId"]

                        print("\nMCP TOOL REQUESTED")
                        print(f"Tool: {tool_name}")

                        print(
                            "Arguments:",
                            json.dumps(tool_input, indent=2)
                        )

                        try:
                            mcp_result = await session.call_tool(
                                name=tool_name,
                                arguments=tool_input
                            )

                            print("\nRAW MCP TOOL RESULT:")
                            print(mcp_result)

                            converted = convert_mcp_result(
                                mcp_result
                            )

                            print("\nMCP TOOL COMPLETED")

                            tool_result = {
                                "toolUseId": tool_use_id,
                                **converted
                            }

                        except Exception as exc:

                            # Log the internal exception locally.
                            print(
                                "\nMCP TOOL EXECUTION FAILED:",
                                repr(exc)
                            )

                            tool_result = {
                                "toolUseId": tool_use_id,
                                "content": [{
                                    "text": (
                                        "The tool operation failed. "
                                        "Do not expose internal error details. "
                                        "Explain that the information is "
                                        "temporarily unavailable."
                                    )
                                }],
                                "status": "error"
                            }

                        tool_results.append(tool_result)

                    if not tool_results:
                        return (
                            "I couldn't complete your request. "
                            "Please try again."
                        )

                    print("\nSENDING MCP RESULTS TO BEDROCK...")

                    messages.append({
                        "role": "user",
                        "content": [
                            {"toolResult": result}
                            for result in tool_results
                        ]
                    })

                    converse_args["messages"] = messages

                    continue

                print(f"Unexpected stop reason: {stop_reason}")

                return (
                    "I couldn't complete your request. "
                    "Please try again."
                )

    print("\nMaximum agent iterations reached.")

    return (
        "I couldn't complete your request within "
        f"{MAX_ITERATIONS} iterations. Please try again."
    )
