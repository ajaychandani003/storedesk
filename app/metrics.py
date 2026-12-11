from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ModelPricing:
    """Amazon Bedrock on-demand token pricing in USD per 1,000,000 tokens."""

    input_per_1m: float
    output_per_1m: float
    cache_write_per_1m: float
    cache_read_per_1m: float


# Current AWS Bedrock pricing (USD per 1M tokens).
# Amazon Nova models have no cache-write surcharge (1.0x input) and 75% cache-read discount (0.25x input).
# Anthropic Claude models use 1.25x input for 5m cache writes and 0.10x input for cache reads.
BEDROCK_PRICING: dict[str, ModelPricing] = {
    "amazon.nova-pro-v1:0": ModelPricing(
        input_per_1m=0.80,
        output_per_1m=3.20,
        cache_write_per_1m=0.80,
        cache_read_per_1m=0.20,
    ),
    "amazon.nova-lite-v1:0": ModelPricing(
        input_per_1m=0.06,
        output_per_1m=0.24,
        cache_write_per_1m=0.06,
        cache_read_per_1m=0.015,
    ),
    "amazon.nova-micro-v1:0": ModelPricing(
        input_per_1m=0.035,
        output_per_1m=0.14,
        cache_write_per_1m=0.035,
        cache_read_per_1m=0.00875,
    ),
    "anthropic.claude-sonnet-4-6": ModelPricing(
        input_per_1m=3.00,
        output_per_1m=15.00,
        cache_write_per_1m=3.75,
        cache_read_per_1m=0.30,
    ),
    "anthropic.claude-haiku-4-5-20251001-v1:0": ModelPricing(
        input_per_1m=1.00,
        output_per_1m=5.00,
        cache_write_per_1m=1.25,
        cache_read_per_1m=0.10,
    ),
}

_CROSS_REGION_PREFIXES = ("apac.", "au.", "us.", "eu.", "global.")


def normalize_model_id(model_id: str) -> str:
    """Strip cross-region inference profile prefix to look up base model pricing."""
    normalized = (model_id or "").strip()
    for prefix in _CROSS_REGION_PREFIXES:
        if normalized.startswith(prefix):
            return normalized[len(prefix) :]
    return normalized


def get_model_pricing(model_id: str) -> ModelPricing:
    """Return ModelPricing for a Bedrock model or cross-region inference profile ID."""
    base_id = normalize_model_id(model_id)
    if base_id in BEDROCK_PRICING:
        return BEDROCK_PRICING[base_id]

    lower = base_id.lower()
    if "nova-lite" in lower:
        return BEDROCK_PRICING["amazon.nova-lite-v1:0"]
    if "nova-micro" in lower:
        return BEDROCK_PRICING["amazon.nova-micro-v1:0"]
    if "nova-pro" in lower:
        return BEDROCK_PRICING["amazon.nova-pro-v1:0"]
    if "haiku" in lower:
        return BEDROCK_PRICING["anthropic.claude-haiku-4-5-20251001-v1:0"]
    if "sonnet" in lower:
        return BEDROCK_PRICING["anthropic.claude-sonnet-4-6"]

    # Default fallback to Nova Pro pricing for unknown models.
    return BEDROCK_PRICING["amazon.nova-pro-v1:0"]


def calculate_cost_usd(
    model_id: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float:
    """Convert Bedrock token counts into USD cost using current model pricing."""
    pricing = get_model_pricing(model_id)
    cost = (
        (input_tokens * pricing.input_per_1m)
        + (output_tokens * pricing.output_per_1m)
        + (cache_write_tokens * pricing.cache_write_per_1m)
        + (cache_read_tokens * pricing.cache_read_per_1m)
    ) / 1_000_000.0
    return cost


@dataclass
class AgentTokenMetrics:
    """Token and USD cost metrics for one agent invocation."""

    agent: str
    model_id: str
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "model_id": self.model_id,
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost_usd, 8),
        }


@dataclass
class ConversationMetrics:
    """Aggregated token, caching, TTFT, and USD cost metrics for a conversation."""

    conversation_id: str = ""
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    ttft_seconds: float | None = None
    agent_breakdown: list[AgentTokenMetrics] = field(default_factory=list)

    def record_agent(
        self,
        agent: str,
        model_id: str,
        model_calls: int,
        input_tokens: int,
        output_tokens: int,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        total_tokens: int | None = None,
    ) -> AgentTokenMetrics:
        computed_total = (
            total_tokens
            if total_tokens is not None
            else (input_tokens + output_tokens + cache_read_tokens + cache_write_tokens)
        )
        cost = calculate_cost_usd(
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_write_tokens=cache_write_tokens,
        )
        entry = AgentTokenMetrics(
            agent=agent,
            model_id=model_id,
            model_calls=model_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_write_tokens=cache_write_tokens,
            total_tokens=computed_total,
            cost_usd=cost,
        )
        self.model_calls += model_calls
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cache_read_tokens += cache_read_tokens
        self.cache_write_tokens += cache_write_tokens
        self.total_tokens += computed_total
        self.cost_usd += cost
        self.agent_breakdown.append(entry)
        return entry

    def format_summary(self) -> str:
        ttft_part = (
            f" | ttft={self.ttft_seconds:.2f}s"
            if self.ttft_seconds is not None
            else ""
        )
        return (
            f"calls={self.model_calls} | input={self.input_tokens} | "
            f"output={self.output_tokens} | cache_read={self.cache_read_tokens} | "
            f"cache_write={self.cache_write_tokens} | cost=${self.cost_usd:.6f}"
            f"{ttft_part}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": round(self.cost_usd, 8),
            "ttft_seconds": (
                round(self.ttft_seconds, 4)
                if self.ttft_seconds is not None
                else None
            ),
            "agent_breakdown": [entry.to_dict() for entry in self.agent_breakdown],
        }
