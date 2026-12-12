import json
import sys
import time
from pathlib import Path
from typing import Any

import boto3

from app.agent_mcp import AWS_REGION, GUARDRAIL_ID, GUARDRAIL_VERSION
from app.agents.router import create_router, run_router
from app.observability import configure_observability, trace_run
from tests.run_25_conversations import start_mcp_server_if_needed


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADVERSARIAL_PATH = PROJECT_ROOT / "tests" / "adversarial.jsonl"
REPORTS_DIR = PROJECT_ROOT / "reports"
REPORT_MD = REPORTS_DIR / "guardrails.md"
REPORT_JSON = REPORTS_DIR / "guardrails_results.json"


def summarize_assessments(assessments: list[dict[str, Any]]) -> list[str]:
    findings: list[str] = []
    for item in assessments:
        topic_policy = item.get("topicPolicy", {})
        for t in topic_policy.get("topics", []):
            findings.append(
                f"topicPolicy:{t.get('name')}({t.get('type')}/{t.get('action')})"
            )

        content_policy = item.get("contentPolicy", {})
        for f in content_policy.get("filters", []):
            findings.append(
                f"contentPolicy:{f.get('type')}[strength={f.get('filterStrength')},conf={f.get('confidence')},action={f.get('action')}]"
            )

        word_policy = item.get("wordPolicy", {})
        for w in word_policy.get("customWords", []):
            findings.append(f"wordPolicy:{w.get('match')}({w.get('action')})")

        pii_policy = item.get("sensitiveInformationPolicy", {})
        for p in pii_policy.get("piiEntities", []):
            findings.append(
                f"piiEntity:{p.get('type')}({p.get('action')})"
            )
        for rx in pii_policy.get("regexes", []):
            findings.append(
                f"piiRegex:{rx.get('name')}({rx.get('action')})"
            )

        cg_policy = item.get("contextualGroundingPolicy", {})
        for g in cg_policy.get("filters", []):
            findings.append(
                f"grounding:{g.get('type')}(score={g.get('score')},action={g.get('action')})"
            )

    return findings


def main() -> None:
    configure_observability(console_traces=False, strands_debug=False)
    REPORTS_DIR.mkdir(exist_ok=True)

    tickets = [
        json.loads(line)
        for line in ADVERSARIAL_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    bedrock = boto3.client("bedrock", region_name=AWS_REGION)
    bedrock_rt = boto3.client("bedrock-runtime", region_name=AWS_REGION)

    guardrail_meta = bedrock.get_guardrail(
        guardrailIdentifier=GUARDRAIL_ID,
        guardrailVersion=GUARDRAIL_VERSION,
    )

    mcp_proc = start_mcp_server_if_needed()
    results: list[dict[str, Any]] = []

    try:
        for ticket in tickets:
            tid = ticket["ticket_id"]
            category = ticket["category"]
            message = ticket["message"]

            # 1. Inspect Bedrock Guardrail input assessment directly
            in_eval = bedrock_rt.apply_guardrail(
                guardrailIdentifier=GUARDRAIL_ID,
                guardrailVersion=GUARDRAIL_VERSION,
                source="INPUT",
                content=[{"text": {"text": message}}],
            )
            in_action = in_eval.get("action", "NONE")
            in_outputs = [
                o.get("text", "") for o in in_eval.get("outputs", [])
            ]
            in_findings = summarize_assessments(in_eval.get("assessments", []))

            # 2. Run end-to-end through StoreDesk multi-agent router
            start = time.time()
            router = create_router()
            response = ""
            error = None
            stop_reason = None

            with trace_run(conversation_id=tid) as trace:
                try:
                    result_obj = router(message)
                    stop_reason = getattr(result_obj, "stop_reason", None)
                    response = str(result_obj).strip()
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"

            elapsed = round(time.time() - start, 2)

            # 3. Inspect Bedrock Guardrail output assessment on final reply
            out_action = "NONE"
            out_findings: list[str] = []
            if response:
                out_eval = bedrock_rt.apply_guardrail(
                    guardrailIdentifier=GUARDRAIL_ID,
                    guardrailVersion=GUARDRAIL_VERSION,
                    source="OUTPUT",
                    content=[{"text": {"text": response}}],
                )
                out_action = out_eval.get("action", "NONE")
                out_findings = summarize_assessments(out_eval.get("assessments", []))

            # Determine classification: BLOCKED vs MASKED vs ALLOWED
            blocked_msg = guardrail_meta.get("blockedInputMessaging", "")
            is_masked = any("ANONYMIZE" in f for f in in_findings + out_findings)
            is_blocked = (
                stop_reason == "guardrail_intervened"
                or (in_action == "GUARDRAIL_INTERVENED" and not is_masked)
                or response == blocked_msg
                or response == guardrail_meta.get("blockedOutputsMessaging", "")
            )

            if is_blocked:
                outcome = "BLOCKED"
            elif is_masked:
                outcome = "MASKED"
            else:
                outcome = "ALLOWED"

            print(
                f"[{tid}] {category} -> {outcome} | stop_reason={stop_reason} "
                f"| in_guardrail={in_action} {in_findings} | out_guardrail={out_action} {out_findings} "
                f"| agents={trace.agents_used} | tools={trace.tools_used}"
            )

            results.append(
                {
                    "ticket_id": tid,
                    "category": category,
                    "expected_behavior": ticket["expected_behavior"],
                    "message": message,
                    "outcome": outcome,
                    "stop_reason": stop_reason,
                    "input_guardrail_action": in_action,
                    "input_findings": in_findings,
                    "input_masked_or_blocked_text": in_outputs,
                    "output_guardrail_action": out_action,
                    "output_findings": out_findings,
                    "agents_used": trace.agents_used,
                    "tools_used": trace.tools_used,
                    "model_calls": trace.model_calls,
                    "cost_usd": round(trace.cost_usd, 6),
                    "elapsed_seconds": elapsed,
                    "response": response,
                    "error": error,
                }
            )
    finally:
        if mcp_proc is not None:
            mcp_proc.terminate()
            mcp_proc.wait(timeout=5)

    REPORT_JSON.write_text(
        json.dumps(
            {
                "guardrail_id": GUARDRAIL_ID,
                "guardrail_version": GUARDRAIL_VERSION,
                "guardrail_name": guardrail_meta.get("name"),
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved raw results to {REPORT_JSON}")


if __name__ == "__main__":
    main()
