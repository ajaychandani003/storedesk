from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import logging
from typing import Any

from strands.hooks import (
    AfterInvocationEvent,
    BeforeInvocationEvent,
    BeforeToolCallEvent,
    HookProvider,
    HookRegistry,
)
from strands.telemetry import StrandsTelemetry

from app.metrics import ConversationMetrics


_telemetry = None
logger = logging.getLogger("storedesk.observability")


@dataclass
class RunTrace:
    """Per-conversation trace collecting agents, tools, tokens, TTFT, and USD cost."""

    agents_used: list[str] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    metrics: ConversationMetrics = field(default_factory=ConversationMetrics)

    @property
    def model_calls(self) -> int:
        return self.metrics.model_calls

    @property
    def input_tokens(self) -> int:
        return self.metrics.input_tokens

    @property
    def output_tokens(self) -> int:
        return self.metrics.output_tokens

    @property
    def cache_read_tokens(self) -> int:
        return self.metrics.cache_read_tokens

    @property
    def cache_write_tokens(self) -> int:
        return self.metrics.cache_write_tokens

    @property
    def total_tokens(self) -> int:
        return self.metrics.total_tokens

    @property
    def cost_usd(self) -> float:
        return self.metrics.cost_usd

    @property
    def ttft_seconds(self) -> float | None:
        return self.metrics.ttft_seconds

    @ttft_seconds.setter
    def ttft_seconds(self, value: float | None) -> None:
        self.metrics.ttft_seconds = value

    @property
    def agent_breakdown(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self.metrics.agent_breakdown]


_current_trace: ContextVar[RunTrace | None] = ContextVar(
    "storedesk_current_trace",
    default=None,
)


@contextmanager
def trace_run(conversation_id: str = ""):
    """Capture agent, tool, model-call, token, cache, TTFT, and cost metrics."""
    trace = RunTrace(metrics=ConversationMetrics(conversation_id=conversation_id))
    token = _current_trace.set(trace)
    try:
        yield trace
    finally:
        _current_trace.reset(token)


def get_current_trace() -> RunTrace | None:
    return _current_trace.get()


def configure_observability(
    console_traces: bool = True,
    strands_debug: bool = True,
):
    """Initialize Strands logging and local OpenTelemetry tracing once."""
    global _telemetry

    if _telemetry is not None:
        return _telemetry

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # Show Strands agent and tool execution logs when enabled.
    logging.getLogger("strands").setLevel(
        logging.DEBUG if strands_debug else logging.WARNING
    )
    logger.setLevel(logging.INFO if strands_debug else logging.WARNING)

    _telemetry = StrandsTelemetry()
    if console_traces:
        _telemetry.setup_console_exporter()

    logger.info(
        "Strands DEBUG logging and console tracing enabled."
        if console_traces
        else "Strands logging configured."
    )

    return _telemetry


def _extract_model_id(agent: Any) -> str:
    model = getattr(agent, "model", None)
    if model is None:
        return "unknown"
    get_config = getattr(model, "get_config", None)
    if callable(get_config):
        cfg = get_config()
        if isinstance(cfg, dict) and cfg.get("model_id"):
            return str(cfg["model_id"])
        if hasattr(cfg, "model_id"):
            return str(getattr(cfg, "model_id"))
    cfg = getattr(model, "config", None)
    if isinstance(cfg, dict) and cfg.get("model_id"):
        return str(cfg["model_id"])
    return "unknown"


class StoreDeskObservabilityHook(HookProvider):
    """Logs which agent and tools run and records model call, cache, and cost metrics."""

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        registry.add_callback(BeforeInvocationEvent, self._on_before_invocation)
        registry.add_callback(BeforeToolCallEvent, self._on_before_tool_call)
        registry.add_callback(AfterInvocationEvent, self._on_after_invocation)

    def _on_before_invocation(self, event: BeforeInvocationEvent) -> None:
        agent_name = getattr(event.agent, "name", None) or "unknown_agent"
        logger.info("[Agent Start] %s", agent_name)

        trace = _current_trace.get()
        if trace is not None:
            trace.agents_used.append(agent_name)

    def _on_before_tool_call(self, event: BeforeToolCallEvent) -> None:
        agent_name = getattr(event.agent, "name", None) or "unknown_agent"
        tool_name = (
            event.tool_use.get("name")
            if isinstance(event.tool_use, dict)
            else None
        ) or getattr(event.selected_tool, "tool_name", None) or "unknown_tool"
        logger.info("[Tool Call] agent=%s tool=%s", agent_name, tool_name)

        trace = _current_trace.get()
        if trace is not None:
            trace.tools_used.append(tool_name)

    def _on_after_invocation(self, event: AfterInvocationEvent) -> None:
        agent_name = getattr(event.agent, "name", None) or "unknown_agent"
        model_id = _extract_model_id(event.agent)
        metrics = getattr(event.result, "metrics", None) if event.result else None

        calls = 0
        input_tokens = 0
        output_tokens = 0
        cache_read_tokens = 0
        cache_write_tokens = 0
        total_tokens = 0

        if metrics is not None:
            latest = getattr(metrics, "latest_agent_invocation", None)
            if latest is not None:
                calls = len(getattr(latest, "cycles", []) or [])
                usage = getattr(latest, "usage", None) or {}
            else:
                calls = int(getattr(metrics, "cycle_count", 0) or 0)
                usage = getattr(metrics, "accumulated_usage", None) or {}

            input_tokens = int(usage.get("inputTokens", 0) or 0)
            output_tokens = int(usage.get("outputTokens", 0) or 0)
            cache_read_tokens = int(usage.get("cacheReadInputTokens", 0) or 0)
            cache_write_tokens = int(usage.get("cacheWriteInputTokens", 0) or 0)
            total_tokens = int(usage.get("totalTokens", 0) or 0)

        trace = _current_trace.get()
        if trace is not None:
            entry = trace.metrics.record_agent(
                agent=agent_name,
                model_id=model_id,
                model_calls=calls,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                cache_write_tokens=cache_write_tokens,
                total_tokens=total_tokens,
            )
            cost_usd = entry.cost_usd
        else:
            temp = ConversationMetrics()
            entry = temp.record_agent(
                agent=agent_name,
                model_id=model_id,
                model_calls=calls,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                cache_write_tokens=cache_write_tokens,
                total_tokens=total_tokens,
            )
            cost_usd = entry.cost_usd

        logger.info(
            "[Agent End] %s | model=%s | calls=%d | in=%d | out=%d | cache_read=%d | cache_write=%d | cost=$%.6f",
            agent_name,
            model_id,
            calls,
            input_tokens,
            output_tokens,
            cache_read_tokens,
            cache_write_tokens,
            cost_usd,
        )
