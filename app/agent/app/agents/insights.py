import base64
import json
from datetime import date, timedelta
from typing import Any

from bedrock_agentcore.tools.code_interpreter_client import CodeInterpreter
from strands import Agent, tool

from app.agent_mcp import AWS_REGION, PRIMARY_MODEL_ID, create_bedrock_model
from app.observability import StoreDeskObservabilityHook


DEFAULT_CHART_FILENAME = "chart.png"

INSIGHTS_SYSTEM_PROMPT = """
You are the StoreDesk Staff Operations Insights Assistant.

You help StoreDesk staff analyze CSV exports of customer orders, returns,
and operational trends using Python inside an isolated Code Interpreter sandbox.

WORKFLOW:
1. You have the `run_python_analysis` tool. When CSV data is supplied, it is
   already uploaded to the sandbox as `orders.csv`.
2. Write clean, self-contained Python code using `pandas` and `matplotlib`
   (use `matplotlib.use("Agg")` before importing `pyplot`).
3. Always inspect the columns and date values of `orders.csv` safely in Python
   instead of assuming exact column names if uncertain. Common columns include
   order date / return date (`order_date`, `created_at`, `returned_at`, `date`),
   status (`status`), and return reason (`return_reason`, `reason`).
4. For questions such as "returns by reason last month":
   - Parse dates robustly with `pd.to_datetime(..., errors="coerce")`.
   - Use the exact full calendar month window provided in `Last calendar month window`
     (`start_date <= date <= end_date` inclusive). Never subtract 1 month from
     today's day-of-month.
   - Filter to returned rows (e.g., `status.astype(str).str.lower() == "returned"` when
     a `status` column is present) and ignore empty/NaN return reasons.
   - Group by return reason, compute exact counts and percentage shares, and
     `print(...)` a clean summary table.
   - Generate a clear bar chart saved to `chart.png` with integer y-axis ticks
     (`from matplotlib.ticker import MaxNLocator`, `ax.yaxis.set_major_locator(MaxNLocator(integer=True))`)
     and exact count labels above each bar
     (`plt.savefig("chart.png", dpi=150, bbox_inches="tight")`, `plt.close()`).
5. Base every number in your final answer strictly on `stdout` returned by
   `run_python_analysis`. Never invent numbers or claim a chart was created
   unless `run_python_analysis` confirms `chart.png` was captured.
6. If no CSV data is available in `orders.csv` and none was provided in the
   request, clearly ask the user to provide the CSV export.
7. Never expose internal `<thinking>` tags or raw stack traces.
""".strip()


def _extract_execution_output(response: dict[str, Any]) -> tuple[str, str, int]:
    """Parse stdout, stderr, and exit code from CodeInterpreter.execute_code response."""
    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    exit_code = 0

    stream = response.get("stream")
    if stream is not None:
        for event in stream:
            if not isinstance(event, dict) or "result" not in event:
                continue
            result = event["result"]
            structured = result.get("structuredContent") or {}
            if structured:
                if structured.get("stdout"):
                    stdout_parts.append(str(structured["stdout"]))
                if structured.get("stderr"):
                    stderr_parts.append(str(structured["stderr"]))
                if "exitCode" in structured and structured["exitCode"] is not None:
                    exit_code = int(structured["exitCode"])
            for item in result.get("content", []):
                if isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                    text_val = str(item["text"])
                    if not structured:
                        stdout_parts.append(text_val)
            if result.get("isError"):
                exit_code = exit_code or 1

    return "\n".join(stdout_parts).strip(), "\n".join(stderr_parts).strip(), exit_code


def _maybe_extract_inline_csv(request: str) -> str | None:
    """Detect inline CSV block in a request if payload.csv_data was omitted."""
    lines = [line.strip() for line in (request or "").splitlines() if line.strip()]
    csv_lines = [line for line in lines if "," in line and not line.endswith("?")]
    if len(csv_lines) >= 2:
        header_cols = len(csv_lines[0].split(","))
        if header_cols >= 2 and all(len(line.split(",")) == header_cols for line in csv_lines[1:4]):
            return "\n".join(csv_lines)
    return None


def run_code_interpreter_analysis(
    *,
    code: str,
    csv_data: str | None = None,
    chart_filename: str = DEFAULT_CHART_FILENAME,
    region_name: str = AWS_REGION,
) -> dict[str, Any]:
    """Execute Python code in an isolated AgentCore Code Interpreter session and download any chart."""
    client = CodeInterpreter(region=region_name)
    client.start()
    try:
        if csv_data and csv_data.strip():
            client.upload_file(
                path="orders.csv",
                content=csv_data,
                description="CSV export of StoreDesk orders",
            )

        exec_response = client.execute_code(code=code, language="python")
        stdout, stderr, exit_code = _extract_execution_output(exec_response)

        chart_bytes: bytes | None = None
        try:
            downloaded = client.download_file(chart_filename)
            if isinstance(downloaded, bytes) and downloaded:
                chart_bytes = downloaded
            elif isinstance(downloaded, str) and downloaded:
                chart_bytes = downloaded.encode("utf-8")
        except FileNotFoundError:
            chart_bytes = None

        return {
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr,
            "chart_filename": chart_filename if chart_bytes else None,
            "chart_bytes": chart_bytes,
        }
    finally:
        try:
            client.stop()
        except Exception as exc:
            print(f"[Insights] Failed to stop CodeInterpreter session cleanly: {exc}")


def create_insights_specialist(
    csv_data: str | None = None,
    chart_collector: list[dict[str, Any]] | None = None,
):
    @tool
    def run_python_analysis(code: str) -> str:
        """
        Execute Python code inside an isolated AgentCore Code Interpreter sandbox.
        When CSV data is provided, it is mounted at `orders.csv`.
        Save any generated chart to `chart.png` so it can be returned to the caller.
        """
        effective_csv = csv_data
        result = run_code_interpreter_analysis(
            code=code,
            csv_data=effective_csv,
            chart_filename=DEFAULT_CHART_FILENAME,
        )

        chart_bytes = result.get("chart_bytes")
        chart_info = "No chart.png generated."
        if isinstance(chart_bytes, bytes) and chart_bytes:
            encoded = base64.b64encode(chart_bytes).decode("ascii")
            if chart_collector is not None:
                chart_collector.append(
                    {
                        "filename": DEFAULT_CHART_FILENAME,
                        "mime_type": "image/png",
                        "size_bytes": len(chart_bytes),
                        "base64": encoded,
                    }
                )
            chart_info = f"Chart captured as {DEFAULT_CHART_FILENAME} ({len(chart_bytes)} bytes)."

        return json.dumps(
            {
                "exit_code": result["exit_code"],
                "stdout": result["stdout"],
                "stderr": result["stderr"],
                "chart": chart_info,
            },
            ensure_ascii=False,
        )

    @tool
    def insights_agent(request: str) -> str:
        """
        Staff-only operational analytics specialist using AgentCore Code Interpreter.
        Use this agent for analyzing CSV order/return exports, calculating return
        counts by reason for a time period (such as last month), and generating charts.
        """
        nonlocal csv_data
        if not csv_data:
            inline_csv = _maybe_extract_inline_csv(request)
            if inline_csv:
                csv_data = inline_csv

        model = create_bedrock_model(
            model_id=PRIMARY_MODEL_ID,
            region_name=AWS_REGION,
        )

        agent = Agent(
            name="insights_agent",
            model=model,
            tools=[run_python_analysis],
            system_prompt=INSIGHTS_SYSTEM_PROMPT,
            hooks=[StoreDeskObservabilityHook()],
            callback_handler=None,
        )

        today = date.today()
        last_month_end = today.replace(day=1) - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        csv_status = (
            f"orders.csv is available ({len(csv_data.splitlines())} lines)."
            if csv_data and csv_data.strip()
            else "No CSV data has been supplied yet."
        )
        enriched_request = (
            f"Reference date (today): {today.isoformat()}\n"
            f"Last calendar month window: {last_month_start.isoformat()} to {last_month_end.isoformat()} (inclusive)\n"
            f"Dataset status: {csv_status}\n\n"
            f"Staff request: {request}"
        )

        result = agent(enriched_request)
        return str(result)

    return insights_agent
