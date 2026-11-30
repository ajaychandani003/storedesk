import json
import os

import boto3

from app.tool_config import TOOL_CONFIG
from app.tools import (
    get_order,
    list_customer_orders,
    check_return_eligibility,
)

# AWS configuration
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

MODEL_ID = os.getenv(
    "STORE_DESK_MODEL_ID",
    "apac.amazon.nova-pro-v1:0"
)

MAX_ITERATIONS = 6

# Bedrock client
bedrock = boto3.client(
    "bedrock-runtime",
    region_name=AWS_REGION
)

# Map model tool names to actual Python functions.
TOOL_FUNCTIONS = {
    "get_order": get_order,
    "list_customer_orders": list_customer_orders,
    "check_return_eligibility": check_return_eligibility,
}

def execute_tool(tool_name, tool_input):
    """Execute the Python function requested by the model."""

    function = TOOL_FUNCTIONS.get(tool_name)

    if function is None:
        raise ValueError(f"Unknown tool: {tool_name}")

    return function(**tool_input)

import re


def clean_customer_response(text):
    """
    Remove reasoning-style tags from customer-facing output.
    """

    # Remove complete thinking blocks.
    text = re.sub(
        r"<thinking>.*?</thinking>",
        "",
        text,
        flags=re.DOTALL | re.IGNORECASE
    )

    # Remove any remaining thinking tags.
    text = re.sub(
        r"</?thinking>",
        "",
        text,
        flags=re.IGNORECASE
    )

    return text.strip()

def run_agent(user_message, system_prompt=None):

    print("\n" + "=" * 60)
    print("CUSTOMER MESSAGE")
    print("=" * 60)
    print(user_message)

    messages = [
        {
            "role": "user",
            "content": [{"text": user_message}]
        }
    ]

    converse_args = {
        "modelId": MODEL_ID,
        "messages": messages,
        "toolConfig": TOOL_CONFIG,
        "inferenceConfig": {
            "temperature": 0,
            "maxTokens": 1000
        }
    }

    if system_prompt:
        converse_args["system"] = [{"text": system_prompt}]

    for iteration in range(MAX_ITERATIONS):

        print(f"\n{'-' * 60}")
        print(f"AGENT ITERATION: {iteration + 1}")
        print("-" * 60)

        response = bedrock.converse(**converse_args)

        stop_reason = response.get("stopReason")
        assistant_message = response["output"]["message"]

        print(f"MODEL STOP REASON: {stop_reason}")

        # Preserve the complete assistant message.
        messages.append(assistant_message)

        # Model has completed its response.
        if stop_reason == "end_turn":

            final_response = [
                block["text"]
                for block in assistant_message.get("content", [])
                if "text" in block
            ]

            answer = "\n".join(final_response)

            # Clean internal reasoning-style tags.
            answer = clean_customer_response(answer)

            print("\nFINAL MODEL RESPONSE:")
            print(answer)
            print("=" * 60)

            return answer

        # Model wants to execute tools.
        if stop_reason == "tool_use":

            tool_results = []

            for block in assistant_message.get("content", []):

                if "toolUse" not in block:
                    continue

                tool_use = block["toolUse"]

                tool_name = tool_use["name"]
                tool_input = tool_use["input"]
                tool_use_id = tool_use["toolUseId"]

                print("\nTOOL REQUESTED")
                print(f"Tool name: {tool_name}")
                print(
                    "Arguments:",
                    json.dumps(tool_input, indent=2)
                )

                try:
                    result = execute_tool(
                        tool_name,
                        tool_input
                    )

                    print("\nTOOL RESULT:")
                    print(json.dumps(
                        result,
                        indent=2,
                        default=str
                    ))

                    tool_result = {
                        "toolUseId": tool_use_id,
                        "content": [
                            {
                                "json": {
                                    "result": result
                                }
                            }
                        ]
                    }

                except Exception as exc:

                    error_message = str(exc)

                    print("\nTOOL EXECUTION ERROR:")
                    print(error_message)

                    tool_result = {
                        "toolUseId": tool_use_id,
                        "content": [
                            {
                                "text": json.dumps({
                                    "error": error_message
                                })
                            }
                        ],
                        "status": "error"
                    }

                tool_results.append(tool_result)

            if tool_results:

                print("\nSENDING TOOL RESULTS BACK TO MODEL...")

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

        return f"Agent stopped. Reason: {stop_reason}"

    print("\nMaximum agent iterations reached.")

    return (
        "I couldn't complete your request within "
        f"{MAX_ITERATIONS} iterations. Please try again."
    )
