import os
from functools import lru_cache

import boto3


PROMPT_REGION = os.getenv(
    "BEDROCK_PROMPT_REGION",
    "ap-southeast-2",
).strip()

PROMPT_VARIANT = "variantOne"


@lru_cache(maxsize=16)
def _load_system_prompt(
    prompt_id: str,
    prompt_version: str,
    prompt_variant: str,
    prompt_region: str,
) -> str:
    """Fetch and cache a published CHAT system prompt from Bedrock."""

    if not all((prompt_id, prompt_version, prompt_variant, prompt_region)):
        raise RuntimeError("Bedrock prompt configuration is incomplete.")

    session = boto3.Session(region_name=prompt_region)
    client = session.client("bedrock-agent")

    response = client.get_prompt(
        promptIdentifier=prompt_id,
        promptVersion=prompt_version,
    )

    variants = response.get("variants", [])
    variant = next(
        (
            item for item in variants
            if item.get("name") == prompt_variant
        ),
        None,
    )

    if variant is None:
        raise RuntimeError(
            f"Prompt variant '{prompt_variant}' was not found "
            f"for prompt {prompt_id}, version {prompt_version}."
        )

    if variant.get("templateType") != "CHAT":
        raise RuntimeError(
            f"Expected a CHAT prompt template, got "
            f"'{variant.get('templateType')}'."
        )

    chat_config = variant.get("templateConfiguration", {}).get("chat", {})
    system_messages = chat_config.get("system", [])

    prompt_parts = [
        message.get("text", "").strip()
        for message in system_messages
        if message.get("text", "").strip()
    ]

    system_prompt = "\n".join(prompt_parts).strip()

    if not system_prompt:
        raise RuntimeError(
            f"No system prompt content found for prompt {prompt_id}, "
            f"version {prompt_version}, variant '{prompt_variant}'."
        )

    return system_prompt


def load_router_system_prompt() -> str:
    """Load the StoreDesk router system prompt."""

    return _load_system_prompt(
        prompt_id=os.getenv("BEDROCK_ROUTER_PROMPT_ID", "B7ZA0UQGT7").strip(),
        prompt_version=os.getenv("BEDROCK_ROUTER_PROMPT_VERSION", "3").strip(),
        prompt_variant=os.getenv(
            "BEDROCK_ROUTER_PROMPT_VARIANT",
            PROMPT_VARIANT,
        ).strip(),
        prompt_region=PROMPT_REGION,
    )


def load_orders_system_prompt() -> str:
    """Load the StoreDesk orders specialist system prompt."""

    return _load_system_prompt(
        prompt_id=os.getenv("BEDROCK_ORDERS_PROMPT_ID", "CG73BWOORI").strip(),
        prompt_version=os.getenv("BEDROCK_ORDERS_PROMPT_VERSION", "1").strip(),
        prompt_variant=os.getenv(
            "BEDROCK_ORDERS_PROMPT_VARIANT",
            PROMPT_VARIANT,
        ).strip(),
        prompt_region=PROMPT_REGION,
    )


def load_product_system_prompt() -> str:
    """Load the StoreDesk product specialist system prompt."""

    return _load_system_prompt(
        prompt_id=os.getenv("BEDROCK_PRODUCT_PROMPT_ID", "IBDZWP5F8E").strip(),
        prompt_version=os.getenv("BEDROCK_PRODUCT_PROMPT_VERSION", "1").strip(),
        prompt_variant=os.getenv(
            "BEDROCK_PRODUCT_PROMPT_VARIANT",
            PROMPT_VARIANT,
        ).strip(),
        prompt_region=PROMPT_REGION,
    )