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


_telemetry = None
logger = logging.getLogger("storedesk.observability")


@dataclass
class RunTrace:
    """Per-conversation trace collecting agents, tools, model calls, and tokens."""

    agents_used: list[str] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    agent_breakdown: list[dict[str, Any]] = field(default_factory=list)


_current_trace: ContextVar[RunTrace | None] = ContextVar(
    "storedesk_current_trace",
    default=None,
)


@contextmanager
def trace_run():
    """Capture agent, tool, model-call, and token metrics for one conversation."""
    trace = RunTrace()
    token = _current_trace.set(trace)
    try:
        yield trace
    finally:
        _current_trace.reset(token)


def get_current_trace() -> RunTrace | None:
    return _current_trace.get()


def configure_observability(console_traces: bool = True):
    """Initialize Strands logging and local OpenTelemetry tracing once."""
    global _telemetry

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # Show Strands agent and tool execution logs.
    logging.getLogger("strands").setLevel(logging.DEBUG)
    logger.setLevel(logging.INFO)

    if _telemetry is not None:
        return _telemetry

    _telemetry = StrandsTelemetry()
    if console_traces:
        _telemetry.setup_console_exporter()

    logger.info(
        "Strands DEBUG logging and console tracing enabled."
        if console_traces
        else "Strands DEBUG logging enabled."
    )

    return _telemetry


class StoreDeskObservabilityHook(HookProvider):
    """Logs which agent and tools run and records model call & token usage."""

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
        metrics = getattr(event.result, "metrics", None) if event.result else None

        calls = 0
        input_tokens = 0
        output_tokens = 0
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
            total_tokens = int(usage.get("totalTokens", 0) or 0)

        logger.info(
            "[Agent End] %s | model_calls=%d | input_tokens=%d | output_tokens=%d | total_tokens=%d",
            agent_name,
            calls,
            input_tokens,
            output_tokens,
            total_tokens,
        )

        trace = _current_trace.get()
        if trace is not None:
            trace.model_calls += calls
            trace.input_tokens += input_tokens
            trace.output_tokens += output_tokens
            trace.total_tokens += total_tokens
            trace.agent_breakdown.append(
                {
                    "agent": agent_name,
                    "model_calls": calls,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                }
            )
