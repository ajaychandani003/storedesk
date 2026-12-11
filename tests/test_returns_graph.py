import ast
import json
import re
import unittest
from typing import Any, AsyncGenerator
from unittest.mock import patch

from strands import tool
from strands.models.model import Model
from strands.types.streaming import StreamEvent
from strands.types.tools import ToolChoice, ToolSpec

from app.agents.returns import returns_specialist
from app.flows.returns_graph import run_returns_graph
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


def _is_affirmatively_damaged(text: str) -> bool:
    lowered = text.lower()
    if re.search(r"\bnot\s+(?:damaged|broken|defective|faulty|cracked)\b", lowered):
        return False
    return bool(
        re.search(
            r"\b(?:damaged|broken|defective|faulty|cracked|wrong item|incorrect item)\b",
            lowered,
        )
    )


class FakeReturnsModel(Model):
    """Deterministic in-memory Model exercising real Strands Graph + Agents + Tools."""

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
        user_texts = []
        tool_results = []
        for msg in prompt:
            for block in msg.get("content", []):
                if isinstance(block, dict):
                    if "text" in block:
                        user_texts.append(block["text"])
                    if "toolResult" in block:
                        tool_results.append(block["toolResult"])

        combined_text = "\n".join(user_texts)
        order_id = _extract_order_id(combined_text)

        if _is_affirmatively_damaged(combined_text):
            payload = {
                "status": "DAMAGED",
                "reason": "Customer reported a damaged or incorrect item; human review required.",
                "order_id": order_id,
            }
        elif tool_results:
            raw_tool = tool_results[-1]["content"][0]["text"]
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

        # Collect full conversation text and tool results seen so far.
        user_texts = []
        tool_results = []
        for msg in messages:
            for block in msg.get("content", []):
                if isinstance(block, dict):
                    if "text" in block:
                        user_texts.append(block["text"])
                    if "toolResult" in block:
                        tool_results.append(block["toolResult"])

        combined_text = "\n".join(user_texts)
        forced_tool = (
            tool_choice.get("tool", {}).get("name")
            if isinstance(tool_choice, dict)
            else None
        )

        # 0. Forced structured output pass for EligibilityResult
        if forced_tool == "EligibilityResult":
            order_id = _extract_order_id(combined_text)
            if _is_affirmatively_damaged(combined_text):
                payload = {
                    "status": "DAMAGED",
                    "reason": "Customer reported a damaged or incorrect item; human review required.",
                    "order_id": order_id,
                }
            elif tool_results:
                raw_tool = tool_results[-1]["content"][0]["text"]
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

        # 1. check_eligibility agent turn (before structured output pass)
        if "return eligibility checker" in sys_text.lower():
            order_id = _extract_order_id(combined_text)
            if _is_affirmatively_damaged(combined_text):
                for ev in _text_events("Customer reported damage; routing to human escalation."):
                    yield ev
                return
            if order_id and not tool_results:
                for ev in _tool_use_events(
                    "elig-tool-1",
                    "check_return_eligibility",
                    {"order_id": order_id},
                ):
                    yield ev
                return
            if tool_results:
                for ev in _text_events(f"Eligibility check completed for order {order_id}."):
                    yield ev
                return
            for ev in _text_events("No order ID provided."):
                yield ev
            return

        # 3. create_return_label agent node
        if "return label assistant" in sys_text.lower():
            order_id = _extract_order_id(combined_text) or "unknown"
            if not tool_results:
                for ev in _tool_use_events(
                    "label-tool-1",
                    "create_mock_return_label",
                    {"order_id": order_id},
                ):
                    yield ev
                return
            raw_label = tool_results[-1]["content"][0]["text"]
            try:
                label_info = json.loads(raw_label)
            except json.JSONDecodeError:
                label_info = ast.literal_eval(raw_label)
            reply = (
                f"Order {order_id} passed the preliminary eligibility check. "
                f"Your mock return label URL is {label_info['label_url']}. "
                "Please note a $5 return fee applies if approved after inspection (3-5 business days)."
            )
            for ev in _text_events(reply):
                yield ev
            return

        # 4. explain_policy agent node
        if "returns policy assistant" in sys_text.lower():
            order_id = _extract_order_id(combined_text)
            if order_id:
                reply = (
                    f"Order {order_id} is not eligible for return: "
                    "the order must be delivered before a return can be evaluated."
                )
            else:
                reply = (
                    "StoreDesk accepts returns within 30 calendar days of delivery. "
                    "Please provide your order number if you would like to start a return."
                )
            for ev in _text_events(reply):
                yield ev
            return

        # 5. escalate_to_human agent node
        if "human-support escalation assistant" in sys_text.lower():
            reply = (
                "We are sorry to hear about the damaged item. Your case requires human support review. "
                "Please provide clear photos of the item and packaging within 7 days of delivery."
            )
            for ev in _text_events(reply):
                yield ev
            return

        # 6. Policy Checker
        if "Policy Compliance Checker" in sys_text:
            draft_match = re.search(
                r"RETURNS SPECIALIST DRAFT:\s*(.*?)\s*Review the draft",
                combined_text,
                re.DOTALL,
            )
            draft = draft_match.group(1).strip() if draft_match else ""
            verdict = {
                "status": "PASS",
                "issues": [],
                "corrected_response": draft,
            }
            for ev in _text_events(json.dumps(verdict)):
                yield ev
            return

        for ev in _text_events("OK"):
            yield ev


class TestReturnsGraph(unittest.TestCase):
    def test_eligible_branch_reaches_create_return_label_even_with_negated_damage(self):
        result, eligibility = run_returns_graph(
            "I want to return order 87. The products are not damaged.",
            eligibility_tools=[check_return_eligibility],
            model_factory=FakeReturnsModel,
        )

        executed_nodes = [node.node_id for node in result.execution_order]
        self.assertEqual(executed_nodes, ["check_eligibility", "create_return_label"])
        self.assertEqual(eligibility["status"], "ELIGIBLE")
        final_text = str(result.execution_order[-1].result.result)
        self.assertIn("https://storedesk.example.com/mock-labels/return-87.pdf", final_text)

    def test_not_eligible_branch_reaches_explain_policy(self):
        result, eligibility = run_returns_graph(
            "Can order 42 be returned?",
            eligibility_tools=[check_return_eligibility],
            model_factory=FakeReturnsModel,
        )

        executed_nodes = [node.node_id for node in result.execution_order]
        self.assertEqual(executed_nodes, ["check_eligibility", "explain_policy"])
        self.assertEqual(eligibility["status"], "NOT_ELIGIBLE")
        final_text = str(result.execution_order[-1].result.result)
        self.assertNotIn("mock-labels", final_text)
        self.assertIn("not eligible", final_text.lower())

    def test_damaged_branch_reaches_escalate_to_human(self):
        result, eligibility = run_returns_graph(
            "I received a damaged product in order 87. The item is broken.",
            eligibility_tools=[check_return_eligibility],
            model_factory=FakeReturnsModel,
        )

        executed_nodes = [node.node_id for node in result.execution_order]
        self.assertEqual(executed_nodes, ["check_eligibility", "escalate_to_human"])
        self.assertEqual(eligibility["status"], "DAMAGED")
        final_text = str(result.execution_order[-1].result.result)
        self.assertIn("human support review", final_text.lower())
        self.assertNotIn("mock-labels", final_text)

    def test_returns_specialist_always_runs_graph_including_general_queries(self):
        with (
            patch("app.flows.returns_graph.create_model", side_effect=FakeReturnsModel),
            patch("app.agents.returns.create_model", side_effect=FakeReturnsModel),
            patch("app.flows.returns_graph.MCPClient") as mock_mcp_cls,
        ):
            mock_client = mock_mcp_cls.return_value.__enter__.return_value
            mock_client.list_tools_sync.return_value = [check_return_eligibility]

            response = returns_specialist("What is your return window?")

        mock_mcp_cls.assert_called_once()
        self.assertIn("30 calendar days", response)


if __name__ == "__main__":
    unittest.main()
