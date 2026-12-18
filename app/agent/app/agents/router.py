import re
import time
from pathlib import Path
from typing import Any, Callable
from strands import Agent
from strands.models import BedrockModel
from strands.session import FileSessionManager
from app.prompt_manager import load_router_system_prompt
from app.agent_mcp import AWS_REGION, PRIMARY_MODEL_ID, create_bedrock_model
from app.agents.insights import create_insights_specialist
from app.agents.orders import create_orders_specialist
from app.agents.returns import create_returns_specialist
from app.agents.product import create_product_specialist
from app.observability import (
    StoreDeskObservabilityHook,
    configure_observability,
    get_current_trace,
    trace_run,
)


ROUTER_MODEL_ID = PRIMARY_MODEL_ID

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SESSIONS_DIR = PROJECT_ROOT / "sessions"

class StreamingTextCallbackHandler:
    """Streams customer-facing text tokens to stdout as they arrive, hiding <thinking> blocks."""

    _OPEN_TAG = "<thinking>"
    _CLOSE_TAG = "</thinking>"

    def __init__(
        self,
        show_tool_status: bool = True,
        stream_to_stdout: bool = True,
    ) -> None:
        self.show_tool_status = show_tool_status
        self.stream_to_stdout = stream_to_stdout
        self.reset()

    def reset(self) -> None:
        self._buf = ""
        self._in_thinking = False
        self._has_emitted = False
        self.printed_any = False
        self.start_time = time.perf_counter()
        self.first_token_time: float | None = None

    @property
    def ttft_seconds(self) -> float | None:
        if self.first_token_time is None:
            return None
        return self.first_token_time - self.start_time

    def _emit(self, text: str) -> None:
        if not self._has_emitted:
            text = text.lstrip()
        if not text:
            return
        if self.first_token_time is None:
            self.first_token_time = time.perf_counter()
        self._has_emitted = True
        self.printed_any = True
        if self.stream_to_stdout:
            print(text, end="", flush=True)

    def _trailing_open_prefix_len(self, text: str) -> int:
        lower = text.lower()
        max_len = min(len(lower), len(self._OPEN_TAG) - 1)
        for length in range(max_len, 0, -1):
            if self._OPEN_TAG.startswith(lower[-length:]):
                return length
        return 0

    def _drain(self, final: bool = False) -> None:
        while self._buf:
            lower = self._buf.lower()
            if self._in_thinking:
                close_idx = lower.find(self._CLOSE_TAG)
                if close_idx != -1:
                    self._buf = self._buf[close_idx + len(self._CLOSE_TAG) :]
                    self._in_thinking = False
                    continue
                if not final:
                    keep = len(self._CLOSE_TAG) - 1
                    if len(self._buf) > keep:
                        self._buf = self._buf[-keep:]
                else:
                    self._buf = ""
                break

            open_idx = lower.find(self._OPEN_TAG)
            if open_idx != -1:
                if open_idx > 0:
                    self._emit(self._buf[:open_idx])
                self._buf = self._buf[open_idx + len(self._OPEN_TAG) :]
                self._in_thinking = True
                continue

            if final:
                self._emit(self._buf)
                self._buf = ""
                break

            hold = self._trailing_open_prefix_len(self._buf)
            emit_len = len(self._buf) - hold
            if emit_len > 0:
                self._emit(self._buf[:emit_len])
                self._buf = self._buf[emit_len:]
            break

    def flush(self) -> None:
        self._drain(final=True)
        if self.printed_any and self.stream_to_stdout:
            print("", flush=True)

    def __call__(self, **kwargs: Any) -> None:
        tool_use = (
            kwargs.get("event", {})
            .get("contentBlockStart", {})
            .get("start", {})
            .get("toolUse")
        )
        if tool_use and self.show_tool_status:
            self._drain(final=True)
            print(f"\n[Consulting {tool_use.get('name', 'tool')}...]", flush=True)

        data = kwargs.get("data", "")
        if data:
            self._buf += data
            self._drain(final=False)

        if kwargs.get("complete"):
            self._drain(final=True)


def create_router(
    session_id: str | None = None,
    storage_dir: str | Path | None = None,
    callback_handler: Callable[..., Any] | None = None,
    authorization: str | None = None,
    *,
    include_insights: bool = False,
    csv_data: str | None = None,
    chart_collector: list[dict[str, Any]] | None = None,
):
    configure_observability()
    if not authorization:
        raise PermissionError('Gateway authorization is required.')
    specialist_tools = [
        create_orders_specialist(authorization),
        create_returns_specialist(authorization),
        create_product_specialist(authorization),
    ]
    if include_insights:
        specialist_tools.append(
            create_insights_specialist(
                csv_data=csv_data,
                chart_collector=chart_collector,
            )
        )

    model = create_bedrock_model(
        model_id=ROUTER_MODEL_ID,
        region_name=AWS_REGION,
    )

    session_manager = None

    if session_id:
        resolved_dir = Path(storage_dir) if storage_dir else DEFAULT_SESSIONS_DIR
        resolved_dir.mkdir(parents=True, exist_ok=True)
        session_manager = FileSessionManager(
            session_id=session_id,
            storage_dir=str(resolved_dir)
        )
    router_system_prompt = (
        load_router_system_prompt()
        + "\n\nCUSTOMER MEMORY CONTEXT:\n"
        "- A <memory>...</memory> block may precede the user message with verified preferences "
        "and summaries from this authenticated customer's previous StoreDesk sessions.\n"
        "- NEVER answer order status, return eligibility, return label generation, refund calculations, "
        "or product price/catalogue requests from <memory> alone — ALWAYS call the appropriate specialist "
        "(orders_specialist, returns_specialist, or product_specialist) so live Gateway tools run.\n"
        "- When a customer shares shopping preferences (preferred shipping speed, product categories, "
        "sizes, delivery preferences, or budget) for StoreDesk purchases, warmly acknowledge and confirm them.\n"
        "- When a customer asks about preferences or context from earlier sessions, answer accurately "
        "using the <memory> block (and also call product_specialist if they request product recommendations)."
    )
    if include_insights:
        router_system_prompt += (
            "\n\n4. insights_agent (STAFF ONLY):\n"
            "   Handles operational CSV analysis, return-reason aggregations,\n"
            "   trends over time (e.g. last month), and generating charts via\n"
            "   Code Interpreter. Delegate all CSV analytics and chart requests\n"
            "   to insights_agent and preserve its verified numbers and chart confirmation."
        )
    router = Agent(
        name="router",
        model=model,
        tools=specialist_tools,
        system_prompt=router_system_prompt,
        session_manager=session_manager,
        hooks=[StoreDeskObservabilityHook()],
        callback_handler=callback_handler,
    )

    return router



def run_router(
    user_message: str,
    session_id: str | None = None,
    router: Agent | None = None,
    storage_dir: str | Path | None = None,
    callback_handler: Callable[..., Any] | None = None,
    quiet: bool = False,
    authorization: str | None = None,
    *,
    include_insights: bool = False,
    csv_data: str | None = None,
    chart_collector: list[dict[str, Any]] | None = None,
):
    configure_observability()
    if router is None:
        if not quiet:
            print("\n[1] Creating Router...")
        router = create_router(
            session_id=session_id,
            storage_dir=storage_dir,
            callback_handler=callback_handler,
            authorization=authorization,
            include_insights=include_insights,
            csv_data=csv_data,
            chart_collector=chart_collector,
        )

    if not quiet:
        print("[2] Sending request to Router...")
    def _invoke(target_router: Agent, prompt_text: str) -> str:
        active_trace = get_current_trace()
        if active_trace is None:
            with trace_run() as trace:
                res = target_router(prompt_text)
                cb = getattr(target_router, "callback_handler", None)
                if hasattr(cb, "ttft_seconds") and trace.ttft_seconds is None:
                    trace.ttft_seconds = cb.ttft_seconds
            if not quiet:
                print(
                    f"[Trace] Agents={trace.agents_used} | Tools={trace.tools_used} "
                    f"| {trace.metrics.format_summary()}"
                )
        else:
            res = target_router(prompt_text)
            cb = getattr(target_router, "callback_handler", None)
            if hasattr(cb, "ttft_seconds") and active_trace.ttft_seconds is None:
                active_trace.ttft_seconds = cb.ttft_seconds

        if hasattr(res, "message"):
            content = res.message.get("content", [])
            text = "\n".join(
                block["text"]
                for block in content
                if isinstance(block, dict) and "text" in block
            )
            text = re.sub(
                r"<thinking>.*?</thinking>",
                "",
                text,
                flags=re.IGNORECASE | re.DOTALL,
            ).strip()
            return text
        return ""

    final_text = _invoke(router, user_message)

    # Guard against transient empty output or Nova output content-filter false positives.
    if (
        not final_text.strip()
        or "blocked by our content filters" in final_text.lower()
    ):
        if not quiet:
            print("[Router] Empty or interrupted reply; retrying cleanly...")
        retry_text = _invoke(
            router,
            "Your previous reply was empty or interrupted before finishing. "
            "Call any needed specialist tool now and return a concise customer-facing answer "
            "without any <thinking> tags.",
        )
        if retry_text.strip():
            final_text = retry_text

    if not quiet:
        print("[3] Router execution completed.")
    return final_text




if __name__ == "__main__":
   
    response = run_router(
            "I am disappointed because my order 42 has not arrived yet. Can you check what happened, explain what happens if the product arrives damaged, and tell me how long a refund would take?"
        )

    print("\nFinal Customer Response:")
    print(response)
