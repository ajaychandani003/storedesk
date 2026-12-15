import atexit
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bedrock_agentcore import BedrockAgentCoreApp
from bedrock_agentcore.runtime.context import RequestContext


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# The MCP server and router run inside the same container.
MCP_HOST = "127.0.0.1"
MCP_PORT = 8000

# Force the runtime to use its bundled local MCP server.
os.environ["STORE_DESK_MCP_URL"] = (
    f"http://{MCP_HOST}:{MCP_PORT}/mcp"
)

SESSION_STORAGE_DIR = (
    Path(tempfile.gettempdir()) / "storedesk" / "sessions"
)

from app.agents.router import run_router


app = BedrockAgentCoreApp()

_mcp_process: subprocess.Popen | None = None


def start_mcp_server() -> None:
    """Start the bundled StoreDesk MCP server and wait until it is ready."""

    global _mcp_process

    if _mcp_process is not None and _mcp_process.poll() is None:
        return

    env = os.environ.copy()

    _mcp_process = subprocess.Popen(
        [sys.executable, "-m", "store_mcp.http_server"],
        cwd=str(PROJECT_ROOT),
        env=env,
    )

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:
        if _mcp_process.poll() is not None:
            raise RuntimeError(
                "StoreDesk MCP server exited during startup. "
                f"Exit code: {_mcp_process.returncode}"
            )

        try:
            with socket.create_connection(
                (MCP_HOST, MCP_PORT),
                timeout=0.5,
            ):
                print("[Runtime] StoreDesk MCP server is ready.")
                return
        except OSError:
            time.sleep(0.25)

    stop_mcp_server()
    raise TimeoutError(
        "StoreDesk MCP server did not start within 30 seconds."
    )


def stop_mcp_server() -> None:
    """Stop the bundled MCP child process."""

    global _mcp_process

    if _mcp_process is None or _mcp_process.poll() is not None:
        return

    _mcp_process.terminate()

    try:
        _mcp_process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        _mcp_process.kill()
        _mcp_process.wait(timeout=5)

    _mcp_process = None


atexit.register(stop_mcp_server)


@app.entrypoint
def invoke_storedesk(
    payload: dict,
    context: RequestContext,
) -> dict:
    """Handle a customer request through the StoreDesk router."""

    if not isinstance(payload, dict):
        raise ValueError("Request payload must be a JSON object.")

    prompt = payload.get("prompt")

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("A non-empty 'prompt' field is required.")

    customer_email = payload.get("customer_email")

    if customer_email is not None:
        if not isinstance(customer_email, str):
            raise ValueError("'customer_email' must be a string.")

        customer_email = customer_email.strip()

    session_id = context.session_id

    if not session_id:
        raise ValueError("AgentCore session ID is missing.")

    # Keep application-provided metadata separate from the customer message.
    router_input = prompt.strip()

    if customer_email:
        router_input = (
            "APPLICATION CONTEXT (provided separately from the "
            "customer's message; do not repeat this information "
            "unless necessary):\n"
            f"Customer email: {customer_email}\n\n"
            "CUSTOMER MESSAGE:\n"
            f"{router_input}"
        )

    SESSION_STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[Runtime] Processing session: {session_id}")

    reply = run_router(
        user_message=router_input,
        session_id=session_id,
        storage_dir=SESSION_STORAGE_DIR,
        quiet=True,
    )

    return {
        "reply": reply,
    }


if __name__ == "__main__":
    start_mcp_server()
    app.run(host="0.0.0.0", port=8080)