import ast
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, AsyncGenerator
from unittest.mock import patch

from strands import tool
from strands.models.model import Model
from strands.types.streaming import StreamEvent
from strands.types.tools import ToolChoice, ToolSpec

from app import cli
from app.agents import router as router_module
from app.tools import check_return_eligibility as check_return_eligibility_data


@tool
def check_return_eligibility(order_id: str) -> dict:
    """Real database-backed check_return_eligibility tool for tests."""
    return check_return_eligibility_data(order_id)


def _text_events(text: str) -> list[StreamEvent]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"start": {}}},
        {"contentBlockDelta": {"delta": {"text": text}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "end_turn"}},
        {
            "metadata": {
                "usage": {"inputTokens": 10, "outputTokens": 10, "totalTokens": 20},
                "metrics": {"latencyMs": 1},
            }
        },
    ]


def _tool_use_events(tool_use_id: str, name: str, tool_input: dict[str, Any]) -> list[StreamEvent]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"start": {"toolUse": {"toolUseId": tool_use_id, "name": name}}}},
        {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(tool_input)}}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "tool_use"}},
        {
            "metadata": {
                "usage": {"inputTokens": 10, "outputTokens": 10, "totalTokens": 20},
                "metrics": {"latencyMs": 1},
            }
        },
    ]


def _extract_order_id(text: str) -> str | None:
    match = re.search(r"\border\s*(?:number|no\.?|#)?\s*[:#-]?\s*(\d+)\b", text, re.IGNORECASE)
    return match.group(1) if match else None


class FakeSessionFlowModel(Model):
    """Fake Model supporting multi-turn Router + Returns Graph + Policy Checker."""

    def __init__(self, *args, **kwargs):
        self.config = {"model_id": "fake-model"}

    def update_config(self, **model_config: Any) -> None:
        self.config.update(model_config)

    def get_config(self) -> Any:
        return self.config

    async def structured_output(
        self,
        output_model: type[Any],
        prompt: list[dict[str, Any]],
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[dict[str, Any], None]:
        all_user_texts = []
        last_tool_result = None
        for msg in prompt:
            for block in msg.get("content", []):
                if isinstance(block, dict):
                    if "text" in block and msg.get("role") == "user":
                        all_user_texts.append(block["text"])
                    if "toolResult" in block:
                        last_tool_result = block["toolResult"]

        latest_is_tool_result = bool(
            prompt
            and prompt[-1].get("role") == "user"
            and any(
                isinstance(b, dict) and "toolResult" in b
                for b in prompt[-1].get("content", [])
            )
        )
        conversation_text = "\n".join(all_user_texts)
        order_id = _extract_order_id(conversation_text)

        if latest_is_tool_result and last_tool_result is not None:
            raw_tool = last_tool_result["content"][0]["text"]
            data = json.loads(raw_tool.replace("'", '"')) if raw_tool.startswith("{") else {}
            eligible = bool(data.get("eligible", False))
            payload = {
                "status": "ELIGIBLE" if eligible else "NOT_ELIGIBLE",
                "reason": data.get("reason", "Checked order eligibility."),
                "order_id": order_id,
            }
        else:
            payload = {
                "status": "NOT_ELIGIBLE",
                "reason": "No order ID was provided to evaluate order return eligibility.",
                "order_id": None,
            }
        yield {"output": output_model(**payload)}

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tool_specs: list[ToolSpec] | None = None,
        system_prompt: str | None = None,
        *,
        tool_choice: ToolChoice | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[StreamEvent, None]:
        sys_text = system_prompt or ""

        all_user_texts = []
        last_tool_result = None
        for msg in messages:
            for block in msg.get("content", []):
                if isinstance(block, dict):
                    if "text" in block and msg.get("role") == "user":
                        all_user_texts.append(block["text"])
                    if "toolResult" in block:
                        last_tool_result = block["toolResult"]

        # Only consider the tool result belonging to the latest turn.
        latest_is_tool_result = bool(
            messages
            and messages[-1].get("role") == "user"
            and any(
                isinstance(b, dict) and "toolResult" in b
                for b in messages[-1].get("content", [])
            )
        )

        conversation_text = "\n".join(all_user_texts)
        forced_tool = (
            tool_choice.get("tool", {}).get("name")
            if isinstance(tool_choice, dict)
            else None
        )

        # 0. Forced structured output pass for EligibilityResult
        if forced_tool == "EligibilityResult":
            order_id = _extract_order_id(conversation_text)
            if last_tool_result is not None and order_id:
                raw_tool = last_tool_result["content"][0]["text"]
                try:
                    data = json.loads(raw_tool)
                except json.JSONDecodeError:
                    data = ast.literal_eval(raw_tool)
                eligible = bool(data.get("eligible", False))
                payload = {
                    "status": "ELIGIBLE" if eligible else "NOT_ELIGIBLE",
                    "reason": data.get("reason", "Checked order eligibility."),
                    "order_id": order_id,
                }
            else:
                payload = {
                    "status": "NOT_ELIGIBLE",
                    "reason": "No order ID was provided to evaluate order return eligibility.",
                    "order_id": None,
                }
            for ev in _tool_use_events("struct-1", "EligibilityResult", payload):
                yield ev
            return

        # 1. Router agent
        if "StoreDesk Customer Support Router" in sys_text:
            if latest_is_tool_result and last_tool_result is not None:
                specialist_text = last_tool_result["content"][0]["text"]
                for ev in _text_events(specialist_text):
                    yield ev
                return

            order_id = _extract_order_id(conversation_text)
            not_damaged = "not damaged" in conversation_text.lower()
            if order_id:
                req = f"I want to return order {order_id}."
                if not_damaged:
                    req += " The product is not damaged."
                for ev in _tool_use_events(
                    f"router-ret-{order_id}",
                    "returns_specialist",
                    {"request": req},
                ):
                    yield ev
                return

            # Turn 1: user started return without order ID -> ask via returns_specialist
            for ev in _tool_use_events(
                "router-ret-initial",
                "returns_specialist",
                {"request": all_user_texts[-1] if all_user_texts else ""},
            ):
                yield ev
            return

        # 3. Returns Graph: check_eligibility
        if "return eligibility checker" in sys_text.lower():
            order_id = _extract_order_id(conversation_text)
            if order_id and not latest_is_tool_result:
                for ev in _tool_use_events(
                    "elig-tool-1",
                    "check_return_eligibility",
                    {"order_id": order_id},
                ):
                    yield ev
                return
            if latest_is_tool_result and last_tool_result is not None:
                for ev in _text_events(f"Eligibility check completed for order {order_id}."):
                    yield ev
                return
            for ev in _text_events("No order ID provided."):
                yield ev
            return

        # 4. Returns Graph: create_return_label
        if "return label assistant" in sys_text.lower():
            order_id = _extract_order_id(conversation_text) or "unknown"
            if not latest_is_tool_result:
                for ev in _tool_use_events(
                    "label-tool-1",
                    "create_mock_return_label",
                    {"order_id": order_id},
                ):
                    yield ev
                return
            raw_label = last_tool_result["content"][0]["text"]
            try:
                label_info = json.loads(raw_label)
            except json.JSONDecodeError:
                label_info = ast.literal_eval(raw_label)
            reply = (
                f"Order {order_id} is eligible for return. "
                f"Mock return label URL: {label_info['label_url']}"
            )
            for ev in _text_events(reply):
                yield ev
            return

        # 5. Returns Graph: explain_policy
        if "returns policy assistant" in sys_text.lower():
            for ev in _text_events(
                "To start your return, please provide your order number so I can check eligibility."
            ):
                yield ev
            return

        # 6. Policy Checker
        if "Policy Compliance Checker" in sys_text:
            draft_match = re.search(
                r"RETURNS SPECIALIST DRAFT:\s*(.*?)\s*Review the draft",
                conversation_text,
                re.DOTALL,
            )
            draft = draft_match.group(1).strip() if draft_match else ""
            verdict = {"status": "PASS", "issues": [], "corrected_response": draft}
            for ev in _text_events(json.dumps(verdict)):
                yield ev
            return

        for ev in _text_events("OK"):
            yield ev


class TestSessionResume(unittest.TestCase):
    def test_cli_start_return_quit_and_resume_same_session_finishes_return(self):
        session_id = "test-return-resume"

        with tempfile.TemporaryDirectory() as tmp_dir:
            sessions_dir = Path(tmp_dir) / "sessions"

            with (
                patch.object(router_module, "DEFAULT_SESSIONS_DIR", sessions_dir),
                patch("app.agent_mcp.BedrockModel", side_effect=lambda **_: FakeSessionFlowModel()),
                patch("app.flows.returns_graph.create_model", side_effect=FakeSessionFlowModel),
                patch("app.agents.returns.create_model", side_effect=FakeSessionFlowModel),
                patch("app.flows.returns_graph.MCPClient") as mock_mcp_cls,
            ):
                mock_client = mock_mcp_cls.return_value.__enter__.return_value
                mock_client.list_tools_sync.return_value = [check_return_eligibility]

                # Run 1: start return without order ID, then quit
                run1_inputs = iter(["I want to return an item. It is not damaged.", "quit"])
                run1_out = io.StringIO()
                with (
                    patch.object(sys, "argv", ["app/cli.py", "--session", session_id]),
                    patch("builtins.input", side_effect=lambda _: next(run1_inputs)),
                    redirect_stdout(run1_out),
                ):
                    cli.main()

                run1_text = run1_out.getvalue()
                self.assertIn("order number", run1_text.lower())

                session_path = sessions_dir / f"session_{session_id}"
                self.assertTrue(session_path.is_dir())

                # Run 2: resume with the same --session and provide only the order ID
                run2_inputs = iter(["Order 87", "quit"])
                run2_out = io.StringIO()
                with (
                    patch.object(sys, "argv", ["app/cli.py", "--session", session_id]),
                    patch("builtins.input", side_effect=lambda _: next(run2_inputs)),
                    redirect_stdout(run2_out),
                ):
                    cli.main()

                run2_text = run2_out.getvalue()
                self.assertIn(
                    "https://storedesk.example.com/mock-labels/return-87.pdf",
                    run2_text,
                )

                # Verify reloaded session contains turns from both CLI runs
                resumed_router = router_module.create_router(session_id=session_id)
                user_history = [
                    block["text"]
                    for msg in resumed_router.messages
                    if msg.get("role") == "user"
                    for block in msg.get("content", [])
                    if isinstance(block, dict) and "text" in block
                ]
                self.assertIn("I want to return an item. It is not damaged.", user_history)
                self.assertIn("Order 87", user_history)


if __name__ == "__main__":
    unittest.main()
