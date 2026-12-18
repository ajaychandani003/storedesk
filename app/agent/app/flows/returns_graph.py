import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal
from pydantic import BaseModel, Field
from strands import Agent, AgentSkills, tool
from strands.models import BedrockModel
from strands.multiagent import GraphBuilder
from strands.multiagent.graph import GraphState
from app.agent_mcp import call_gateway_tool

from app.agent_mcp import (
    AWS_REGION,
    FAST_MODEL_ID,
    MCP_ENDPOINT,
    create_bedrock_model,
)
from app.observability import StoreDeskObservabilityHook

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RETURNS_POLICY_PATH = PROJECT_ROOT / "docs" / "returns-policy.md"
RETURNS_POLICY = RETURNS_POLICY_PATH.read_text(encoding="utf-8")


# --------------------------------------------------
# Structured eligibility result
# --------------------------------------------------

class EligibilityResult(BaseModel):
    status: Literal["ELIGIBLE", "NOT_ELIGIBLE", "DAMAGED"]
    reason: str = Field(description="Reason for the eligibility decision")
    order_id: str | None = Field(
        default=None,
        description="Order ID extracted from the request, if provided",
    )


def create_model(model_id: str = FAST_MODEL_ID):
    return create_bedrock_model(
        model_id=model_id,
        region_name=AWS_REGION,
    )


DAMAGE_KEYWORDS = (
    "damaged",
    "broken",
    "defective",
    "faulty",
    "cracked",
    "wrong item",
    "incorrect item",
)


def customer_reported_damage(request: str) -> bool:
    if not isinstance(request, str):
        return False

    text = request.lower()

    return any(
        re.search(rf"\b{re.escape(keyword)}\b", text)
        for keyword in DAMAGE_KEYWORDS
    )


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def create_skills_plugin(*skill_names: str) -> AgentSkills:
    return AgentSkills(
        skills=[
            PROJECT_ROOT / "skills" / skill_name
            for skill_name in skill_names
        ],
        strict=True,
    )



@tool
def create_mock_return_label(order_id: str = "unknown") -> dict:
    """
    Generate a mock return shipping label URL for an eligible order.

    This is a mock implementation for development and testing.
    """
    clean_id = re.sub(r"[^A-Za-z0-9_-]", "", str(order_id or "").strip())
    if not clean_id:
        clean_id = "unknown"

    return {
        "status": "MOCK_LABEL_CREATED",
        "order_id": clean_id,
        "label_url": f"https://storedesk.example.com/mock-labels/return-{clean_id}.pdf",
    }


# --------------------------------------------------
# Node 1: Check eligibility
# --------------------------------------------------

def create_eligibility_agent(
    eligibility_tools,
    model_factory: Callable[[], object] | None = None,
):
    if not eligibility_tools:
        raise RuntimeError(
            "check_return_eligibility MCP tool not found"
        )

    factory = model_factory or create_model

    return Agent(
        name="check_eligibility",
        model=factory(),
        tools=eligibility_tools,
        structured_output_model=EligibilityResult,
        hooks=[StoreDeskObservabilityHook()],
        callback_handler=None,
        system_prompt="""
You are the StoreDesk return eligibility checker.

First, carefully inspect the customer's request and determine
whether the customer is positively reporting a product issue.

IMPORTANT: Handle negation correctly.

- "The product is damaged" means DAMAGED.
- "The product is not damaged" does NOT mean DAMAGED.
- "The item is not defective" does NOT mean DAMAGED.
- "I received the wrong item" means DAMAGED.
- "The product is broken" means DAMAGED.
- "The product is not broken" does NOT mean DAMAGED.

Only classify a request as DAMAGED when the customer
affirmatively reports damage, a defect, or an incorrect item.

Do not classify a product issue based only on the presence
of words such as damaged, broken, defective, or faulty.

1. DAMAGED:
   If the customer explicitly reports an actual damaged,
   broken, defective, faulty, or incorrect item:
   - Return status DAMAGED.
   - Set order_id if an order ID was provided, otherwise null.
   - Explain briefly that human review is required.
   - Do not call check_return_eligibility.

2. ORDER ELIGIBILITY CHECK:
   If an order ID is supplied and the item is NOT reported as damaged:
   - Extract the supplied order ID exactly.
   - Call check_return_eligibility using that order ID.
   - Set order_id to the supplied order ID.
   - Return ELIGIBLE if the tool confirms eligibility.
   - Return NOT_ELIGIBLE if the tool confirms ineligibility.
   - Use the tool's actual reason.

3. GENERAL POLICY OR MISSING ORDER ID:
   If no order ID is provided and no damage/defect is reported:
   - Do not call check_return_eligibility.
   - Return status NOT_ELIGIBLE.
   - Set order_id to null.
   - Set reason to either "General return policy inquiry (no order ID provided)."
     or "No order ID was provided to evaluate order return eligibility."
""",
    )


# --------------------------------------------------
# Node 2: Create return label (mock)
# --------------------------------------------------

def _build_gateway_return_label_tools(authorization: str):
    """Wrap mock return label and refund calculator tools to invoke StoreDesk Gateway."""

    @tool
    def create_mock_return_label(order_id: str = "unknown") -> dict:
        """Create a mock return shipping label via the StoreDesk Gateway."""
        return call_gateway_tool(
            authorization,
            "create_mock_return_label",
            {"order_id": str(order_id)},
        )

    @tool
    def calculate_order_refund(
        order_id: str,
        returned_items: list[dict] | None = None,
        returned_item_name: str | None = None,
        returned_quantity: int | None = None,
        discount_total: float = 0.0,
        shipping_amount: float = 0.0,
        faulty: bool = False,
    ) -> dict:
        """
        Calculate the exact refund amount for an order via the StoreDesk Gateway.
        For a full-order return, omit returned_items (or pass returned_item_name="ALL").
        For a partial return, pass returned_items=[{"product_id": int, "quantity": int}] or returned_item_name.
        """
        args: dict = {
            "order_id": str(order_id),
            "discount_total": float(discount_total or 0.0),
            "shipping_amount": float(shipping_amount or 0.0),
            "faulty": bool(faulty),
        }
        if returned_items:
            is_all = any(
                isinstance(item, dict)
                and (
                    str(item.get("name", "")).strip().lower() in {"all", "full", "*"}
                    or str(item.get("product_id", "")).strip().lower() in {"all", "full", "*"}
                )
                for item in returned_items
            )
            if not is_all:
                args["returned_items"] = returned_items
        elif returned_item_name and str(returned_item_name).strip().lower() not in {"all", "full", "*"}:
            entry: dict = {"name": str(returned_item_name).strip()}
            if returned_quantity is not None:
                entry["quantity"] = int(returned_quantity)
            args["returned_items"] = [entry]
        return call_gateway_tool(
            authorization,
            "calculate_order_refund",
            args,
        )

    return [create_mock_return_label, calculate_order_refund]


def create_return_label_agent(
    model_factory: Callable[[], object] | None = None,
    authorization: str | None = None,
):
    factory = model_factory or create_model
    if authorization:
        label_tools = _build_gateway_return_label_tools(authorization)
    else:
        from app.flows.refund_tools import calculate_order_refund

        label_tools = [
            create_mock_return_label,
            calculate_order_refund,
        ]
    return Agent(
        name="create_return_label",
        model=factory(),
        tools=label_tools,
        plugins=[
            create_skills_plugin(
                "refund-calc",
                "brand-voice",
            )
        ],
        hooks=[StoreDeskObservabilityHook()],
        callback_handler=None,
        system_prompt=f"""
You are the StoreDesk return label assistant.

The customer's order has passed the preliminary return eligibility
check performed by the check_eligibility node.

StoreDesk Returns Policy:
{RETURNS_POLICY}

Your responsibilities:
1. Extract the order_id from the check_eligibility output (or original task)
   and call create_mock_return_label(order_id=...) to generate a mock return
   shipping label URL.
2. Confirm that the order passed the preliminary eligibility check, using
   the actual reason from check_eligibility.
3. Provide the exact mock return label URL returned by create_mock_return_label.
4. Explain the return conditions from policy:
   - The product must be unused and in its original condition, with original
     packaging, accessories, manuals, and tags where applicable.
   - A standard $5 return fee applies per approved return request (deducted
     from the refund; waived for confirmed fulfillment errors or defects).
   - If the eligibility result mentions excluded final-sale items, clearly
     note that those final-sale items are excluded.
   - Refund inspection takes 3-5 business days after receipt, and payment
     providers may take 5-10 business days to display the refund.
5. Clarify that preliminary eligibility and the mock return label are subject
   to inspection upon receipt and do not guarantee final return or refund approval.
   Never describe preliminary eligibility as "approved" or "preliminarily approved".

REFUND CALCULATION RULES:

- Whenever a customer asks for a refund amount, ALWAYS call
  calculate_order_refund yourself (never ask the customer to call any tool).
- Never estimate or calculate refund amounts manually.
- For a full return, call calculate_order_refund(order_id=...) with returned_item_name="ALL".
- For a partial return, provide the exact product name and returned quantity.
- Use the exact refund_total returned by the calculator.
- Explain the returned item subtotal, discount share, return fee,
  and shipping refund when relevant.
- Disclose any missing discount or shipping data mentioned in data_notes.
- Never claim that a calculated refund has been processed or approved.
- Do not treat an unconfirmed customer-reported defect as a confirmed fault.

Important:
- Always call create_mock_return_label and include its exact label_url.
- Do not invent a different URL.
- Be polite, clear, and concise.
""",
    )


# --------------------------------------------------
# Node 3: Explain policy
# --------------------------------------------------

def create_policy_agent(
    model_factory: Callable[[], object] | None = None,
):
    factory = model_factory or create_model
    return Agent(
        name="explain_policy",
        model=factory(),
        plugins=[
            create_skills_plugin("brand-voice")
        ],
        hooks=[StoreDeskObservabilityHook()],
        callback_handler=None,
        system_prompt=f"""
You are the StoreDesk returns policy assistant.

You will receive:
- The original customer request.
- The eligibility result from the check_eligibility node.

Official StoreDesk Returns Policy:
{RETURNS_POLICY}

Your responsibilities:
1. Read the check_eligibility result carefully.
2. If the customer asked about a specific order that is NOT_ELIGIBLE:
   - Explain the exact reason the order is not eligible using the actual
     reason returned by check_eligibility.
3. If no order ID was provided because the customer asked a general policy
   question (return window, final-sale rules, return fees, refund timelines,
   return process, exchanges):
   - Answer their policy questions accurately using the official policy above.
4. If the customer wants to start a return without providing an order number:
   - Politely ask them to provide their order number so you can check
     eligibility and generate a return label if eligible.
5. Be polite, professional, and concise.

Important:
- Do not invent policy details or order details.
- Do not promise exceptions.
- Do not approve or process refunds.
- Do not generate or provide a return shipping label.
""",
    )


# --------------------------------------------------
# Node 4: Escalate to human
# --------------------------------------------------

def create_escalation_agent(
    model_factory: Callable[[], object] | None = None,
):
    factory = model_factory or create_model
    return Agent(
        name="escalate_to_human",
        model=factory(),
        plugins=[
            create_skills_plugin("brand-voice")
        ],
        hooks=[StoreDeskObservabilityHook()],
        callback_handler=None,
        system_prompt=f"""
You are the StoreDesk human-support escalation assistant.

You will receive:
- The original customer request.
- The result from the check_eligibility node.

The customer has reported a damaged, defective, or incorrect item.

Official StoreDesk Returns Policy (Damaged / Incorrect Products):
{RETURNS_POLICY}

Your responsibilities:
1. Acknowledge the customer's problem empathetically.
2. Explain that human support review is required.
3. You MUST explicitly include both of these policy facts in your reply:
   - Damaged or incorrect items must be reported within 7 days of delivery.
   - The $5 return fee is waived if confirmed to be a StoreDesk fulfillment
     error or defective product (never state it is already confirmed).
4. Ask ONLY for missing information not already provided in the request:
   - Order number (omit if already provided)
   - Description of the problem (omit if already provided)
   - Clear photos of the item
   - Packaging photos, if damaged

Important:
- Do not reject the claim based on the standard change-of-mind
  return window.
- Do not promise a refund or replacement.
- Do not claim the fulfillment error or defect is already confirmed.
- Do not list or re-ask for information the customer has already provided.
""",
    )


# --------------------------------------------------
# Conditional edge functions
# --------------------------------------------------

def get_eligibility_status(state: GraphState) -> str:
    node_result = state.results.get("check_eligibility")

    if node_result is None or node_result.result is None:
        raise RuntimeError("Eligibility node did not return a result")

    result = node_result.result
    structured = getattr(result, "structured_output", None)

    if not isinstance(structured, EligibilityResult):
        raise RuntimeError(
            "Eligibility node returned invalid structured output"
        )

    return structured.status


def is_eligible(state: GraphState) -> bool:
    return get_eligibility_status(state) == "ELIGIBLE"


def is_not_eligible(state: GraphState) -> bool:
    return get_eligibility_status(state) == "NOT_ELIGIBLE"


def is_damaged(state: GraphState) -> bool:
    return get_eligibility_status(state) == "DAMAGED"


# --------------------------------------------------
# Build and run graph
# --------------------------------------------------

def build_returns_graph(
    eligibility_tools,
    model_factory: Callable[[], object] | None = None,
    authorization: str | None = None,
):
    builder = GraphBuilder()

    builder.set_max_node_executions(5)
    builder.set_execution_timeout(300)
    builder.set_node_timeout(120)

    builder.add_node(
        create_eligibility_agent(eligibility_tools, model_factory=model_factory),
        node_id="check_eligibility",
    )

    builder.add_node(
        create_return_label_agent(
            model_factory=model_factory,
            authorization=authorization,
        ),
        node_id="create_return_label",
    )

    builder.add_node(
        create_policy_agent(model_factory=model_factory),
        node_id="explain_policy",
    )

    builder.add_node(
        create_escalation_agent(model_factory=model_factory),
        node_id="escalate_to_human",
    )

    builder.set_entry_point("check_eligibility")

    builder.add_edge(
        "check_eligibility",
        "create_return_label",
        condition=is_eligible,
    )

    builder.add_edge(
        "check_eligibility",
        "explain_policy",
        condition=is_not_eligible,
    )

    builder.add_edge(
        "check_eligibility",
        "escalate_to_human",
        condition=is_damaged,
    )

    return builder.build()


_ORDER_ID_PATTERN = re.compile(
    r"\border\s*(?:number|no\.?|#)?\s*[:#-]?\s*(\d+)\b",
    re.IGNORECASE,
)
_NEGATED_DAMAGE_PATTERN = re.compile(
    r"\b(?:not|no|never|without|neither)\s+(?:be\s+|been\s+|arrive[ds]?\s+)?"
    r"(?:damaged|broken|defective|faulty|cracked|wrong\s+item|incorrect\s+item)\b",
    re.IGNORECASE,
)
_AFFIRMATIVE_DAMAGE_PATTERN = re.compile(
    r"\b(?:damaged|broken|defective|faulty|cracked|wrong\s+item|incorrect\s+item)\b",
    re.IGNORECASE,
)


@dataclass
class _FastStatus:
    value: str = "completed"


@dataclass
class _FastNodeOutput:
    result: Any


@dataclass
class _FastNodeExecution:
    node_id: str
    result: _FastNodeOutput


@dataclass
class _FastGraphResult:
    status: _FastStatus
    execution_order: list[_FastNodeExecution]
    failed_nodes: list[str]
    interrupted_nodes: list[str]


def _classify_fast_path(
    customer_request: str,
    authorization: str,
) -> EligibilityResult | None:
    """
    Deterministically resolve clear eligibility branches in 0 LLM calls so
    returns_specialist only invokes a single generation node. Returns None to
    fall back to the full Strands Graph when phrasing is ambiguous.
    """
    text = customer_request or ""
    order_ids = _ORDER_ID_PATTERN.findall(text)
    if len(set(order_ids)) > 1:
        return None

    has_negated_damage = bool(_NEGATED_DAMAGE_PATTERN.search(text))
    cleaned_for_damage = _NEGATED_DAMAGE_PATTERN.sub(" ", text)
    has_affirmative_damage = bool(_AFFIRMATIVE_DAMAGE_PATTERN.search(cleaned_for_damage))

    # Ambiguous damage phrasing: let the full eligibility agent decide.
    if has_negated_damage and has_affirmative_damage:
        return None

    order_id = order_ids[0] if order_ids else None

    if has_affirmative_damage:
        return EligibilityResult(
            status="DAMAGED",
            reason="Customer reported a damaged or incorrect item; human review required.",
            order_id=order_id,
        )

    if order_id is not None:
        raw = call_gateway_tool(
            authorization,
            "check_return_eligibility",
            {"order_id": order_id},
        )
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                return None
        if not isinstance(raw, dict):
            return None
        eligible = bool(raw.get("eligible", False))
        reason = str(raw.get("reason") or "Checked order eligibility.")
        return EligibilityResult(
            status="ELIGIBLE" if eligible else "NOT_ELIGIBLE",
            reason=reason,
            order_id=order_id,
        )

    return EligibilityResult(
        status="NOT_ELIGIBLE",
        reason="General return policy inquiry (no order ID provided).",
        order_id=None,
    )


def _run_branch_node(
    customer_request: str,
    eligibility: EligibilityResult,
    model_factory: Callable[[], object] | None = None,
    authorization: str | None = None,
) -> _FastGraphResult:
    if eligibility.status == "ELIGIBLE":
        node_id = "create_return_label"
        agent = create_return_label_agent(
            model_factory=model_factory,
            authorization=authorization,
        )
    elif eligibility.status == "DAMAGED":
        node_id = "escalate_to_human"
        agent = create_escalation_agent(model_factory=model_factory)
    else:
        node_id = "explain_policy"
        agent = create_policy_agent(model_factory=model_factory)

    node_prompt = (
        f"Original Task: {customer_request}\n"
        "Inputs from previous nodes:\n"
        "From check_eligibility:\n"
        f"  - Agent: {eligibility.model_dump_json()}"
    )
    agent_result = agent(node_prompt)
    return _FastGraphResult(
        status=_FastStatus("completed"),
        execution_order=[
            _FastNodeExecution(
                node_id=node_id,
                result=_FastNodeOutput(result=agent_result),
            )
        ],
        failed_nodes=[],
        interrupted_nodes=[],
    )


def run_returns_graph(
    customer_request: str,
    *,
    authorization: str | None = None,
    eligibility_tools=None,
    model_factory: Callable[[], object] | None = None,
):
    if eligibility_tools is None:
        if not authorization:
            raise PermissionError("Gateway authorization is missing.")

        if model_factory is None:
            fast_eligibility = _classify_fast_path(customer_request, authorization)
            if fast_eligibility is not None:
                fast_result = _run_branch_node(
                    customer_request,
                    fast_eligibility,
                    model_factory=None,
                    authorization=authorization,
                )
                return fast_result, fast_eligibility.model_dump()

        @tool
        def check_return_eligibility(order_id: str):
            """Check whether an authenticated customer's order is eligible for return."""
            return call_gateway_tool(
                authorization,
                "check_return_eligibility",
                {"order_id": str(order_id)},
            )

        graph = build_returns_graph(
            [check_return_eligibility],
            model_factory=model_factory,
            authorization=authorization,
        )
        result = graph(customer_request)
    else:
        graph = build_returns_graph(
            eligibility_tools,
            model_factory=model_factory,
        )
        result = graph(customer_request)

    if result.status.value != "completed":
        raise RuntimeError(
            f"Returns graph execution failed: {result.status.value}"
        )

    eligibility_node = next(
        (
            node for node in result.execution_order
            if node.node_id == "check_eligibility"
        ),
        None,
    )

    if eligibility_node is None or eligibility_node.result is None:
        raise RuntimeError(
            "Could not retrieve the eligibility node result"
        )

    structured = getattr(
        eligibility_node.result.result,
        "structured_output",
        None,
    )

    if not isinstance(structured, EligibilityResult):
        raise RuntimeError(
            "Invalid structured eligibility result"
        )

    return result, structured.model_dump()
