"""
Authenticated remote-only StoreDesk benchmark for the deployed Amazon Bedrock
AgentCore runtime.

This script:
- Reads TEST_CASES from the existing local benchmark file using AST (without importing it).
- Invokes only the deployed AgentCore runtime through boto3.
- Uses a fresh AgentCore session ID for each test case.
- Passes a Cognito ID token to the runtime as gateway_authorization.
- Evaluates customer-facing response checks.
- Marks agent/tool routing checks as NOT VERIFIED because runtime.py returns only {"reply": "..."}.

Before running, set STOREDESK_GATEWAY_AUTHORIZATION to a valid Cognito ID token.
The token is never printed or written to the report.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_REGION = "ap-southeast-2"
DEFAULT_RUNTIME_ARN = (
    "arn:aws:bedrock-agentcore:ap-southeast-2:480749289257:"
    "runtime/StoreDeskAgentCore_default_agent-CL62DVBVQv"
)
STRICT_FACTUAL_CASES = {
    "T01", "T02", "T05", "T06", "T07", "T08", "T09", "T10",
    "T11", "T12", "T13", "T15", "T16", "T21", "T22", "T23",
    "T24", "T25",
}


def load_gateway_authorization() -> str:
    """Load the Cognito ID token without displaying or persisting it."""
    token = os.environ.get("STOREDESK_GATEWAY_AUTHORIZATION", "").strip()

    if not token:
        raise RuntimeError(
            "Missing STOREDESK_GATEWAY_AUTHORIZATION environment variable. "
            "Set it to a valid Cognito ID token before running this benchmark."
        )

    if token.lower().startswith("bearer "):
        token = token[7:].strip()

    if not token:
        raise RuntimeError("STOREDESK_GATEWAY_AUTHORIZATION is empty.")

    return f"Bearer {token}"


def load_test_cases(source_file: Path) -> list[dict[str, Any]]:
    """Read the TEST_CASES literal without importing local agent code."""
    source = source_file.read_text(encoding="utf-8-sig")
    tree = ast.parse(source, filename=str(source_file))

    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            target = node.target
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        else:
            continue

        if isinstance(target, ast.Name) and target.id == "TEST_CASES":
            if node.value is None:
                break
            value = ast.literal_eval(node.value)
            if not isinstance(value, list):
                raise TypeError("TEST_CASES must be a list.")
            return value

    raise RuntimeError(f"Could not find a literal TEST_CASES list in {source_file}")


def read_runtime_reply(response: dict[str, Any]) -> str:
    body = response.get("response")
    if body is None:
        raise RuntimeError(
            "AgentCore response did not contain a 'response' stream. "
            f"Available keys: {list(response.keys())}"
        )

    raw = body.read() if hasattr(body, "read") else body
    if isinstance(raw, bytes):
        raw_text = raw.decode("utf-8", errors="replace")
    else:
        raw_text = str(raw)

    try:
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict):
            reply = parsed.get("reply")
            if isinstance(reply, str):
                return reply
            if isinstance(parsed.get("response"), str):
                return parsed["response"]
        if isinstance(parsed, str):
            return parsed
    except json.JSONDecodeError:
        pass

    return raw_text


def evaluate_remote_response(
    case: dict[str, Any],
    response_text: str,
    error: str | None,
) -> tuple[list[str], dict[str, str]]:
    issues: list[str] = []
    checks = {
        "customer_response": "PASS",
        "agent_routing": "NOT_VERIFIED",
        "tool_routing": "NOT_VERIFIED",
    }

    if error:
        issues.append(f"Execution error: {error}")
        checks["customer_response"] = "ERROR"
        return issues, checks

    lower_response = response_text.lower()

    if not response_text.strip():
        issues.append("Empty response returned.")
    if re.search(r"</?thinking>", response_text, re.IGNORECASE):
        issues.append("Internal <thinking> tag leaked in final response.")
    if "content filters" in lower_response:
        issues.append("Bedrock content filter interrupted the response.")

    required = case.get("required_any", [])
    if required:
        if case.get("id") in STRICT_FACTUAL_CASES:
            missing = [
                token for token in required
                if str(token).lower() not in lower_response
            ]
            if missing:
                issues.append(
                    f"Missing required response detail(s): {missing}"
                )
        elif not any(str(token).lower() in lower_response for token in required):
            issues.append(
                f"Response missing any expected keyword from: {required}"
            )

    for bad_token in case.get("forbidden_any", []):
        if str(bad_token).lower() in lower_response:
            issues.append(
                f"Response contains forbidden content: {bad_token!r}"
            )

    checks["customer_response"] = "PASS" if not issues else "FAIL"
    return issues, checks


def invoke_runtime_with_jwt(
    *,
    region: str,
    runtime_arn: str,
    session_id: str,
    authorization: str,
    payload: dict[str, Any],
    qualifier: str = "DEFAULT",
    timeout: int = 180,
) -> str:
    """Invoke a CUSTOM_JWT AgentCore runtime over HTTPS using a Bearer token."""
    encoded_arn = urllib.parse.quote(runtime_arn, safe="")
    encoded_qualifier = urllib.parse.quote(qualifier, safe="")
    url = (
        f"https://bedrock-agentcore.{region}.amazonaws.com/"
        f"runtimes/{encoded_arn}/invocations?qualifier={encoded_qualifier}"
    )

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": authorization,
            "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": session_id,
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"HTTP {exc.code} from AgentCore runtime: {err_body}"
        ) from exc

    return read_runtime_reply({"response": raw_text})


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the 25 authenticated StoreDesk cases against deployed AgentCore."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parent / "run_25_conversations.py",
        help="Existing benchmark file containing TEST_CASES.",
    )
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--runtime-arn", default=DEFAULT_RUNTIME_ARN)
    parser.add_argument(
        "--profile",
        default=None,
        help="Optional AWS CLI profile name. Uses the default credential chain if omitted.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "reports"
        / "remote_gateway_results.json",
        help="Separate output report path for the authenticated Gateway benchmark.",
    )
    args = parser.parse_args()

    # Validate credentials before starting any runtime invocations.
    gateway_authorization = load_gateway_authorization()

    cases = load_test_cases(args.source)
    if len(cases) != 25:
        raise RuntimeError(
            f"Expected 25 test cases in {args.source}, found {len(cases)}. "
            "Stopping without invoking the runtime."
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    suite_start = time.perf_counter()

    print(f"Authenticated remote AgentCore benchmark: {len(cases)} cases")
    print(f"Region: {args.region}")
    print(f"Runtime ARN: {args.runtime_arn}")
    print("Execution mode: REMOTE ONLY (CUSTOM_JWT Bearer auth)")
    print("Gateway authorization: loaded from environment (token hidden)")
    print("Each test receives a fresh AgentCore session ID.\n")

    for index, case in enumerate(cases, start=1):
        case_id = str(case.get("id", f"CASE-{index:02d}"))
        case_name = str(case.get("name", "Unnamed test"))
        prompt = case.get("prompt")

        print(f"[{index:02d}/{len(cases)}] {case_id}: {case_name}")

        if not isinstance(prompt, str) or not prompt.strip():
            error = "Test case has no valid prompt."
            response_text = ""
            elapsed = 0.0
        else:
            session_id = f"storedesk-benchmark-{uuid.uuid4().hex}"
            started = time.perf_counter()
            error = None
            response_text = ""

            try:
                response_text = invoke_runtime_with_jwt(
                    region=args.region,
                    runtime_arn=args.runtime_arn,
                    session_id=session_id,
                    authorization=gateway_authorization,
                    payload={"prompt": prompt},
                )
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"

            elapsed = round(time.perf_counter() - started, 3)

        issues, checks = evaluate_remote_response(case, response_text, error)
        status = "PASS" if not issues else ("ERROR" if error else "FAIL")

        result = {
            "id": case_id,
            "category": case.get("category"),
            "name": case_name,
            "prompt": prompt,
            "status": status,
            "checks": checks,
            "issues": issues,
            "response": response_text,
            "error": error,
            "elapsed_seconds": elapsed,
            "agent_routing": "NOT_VERIFIED",
            "tool_routing": "NOT_VERIFIED",
        }
        results.append(result)

        print(f"    {status} | {elapsed:.3f}s")
        for issue in issues:
            print(f"    - {issue}")

    total_elapsed = round(time.perf_counter() - suite_start, 3)
    passed = sum(item["status"] == "PASS" for item in results)
    failed = sum(item["status"] == "FAIL" for item in results)
    errors = sum(item["status"] == "ERROR" for item in results)

    report = {
        "benchmark": "StoreDesk AgentCore Remote Gateway Benchmark",
        "execution_mode": "remote_only",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "region": args.region,
        "runtime_arn": args.runtime_arn,
        "source_test_file": str(args.source.resolve()),
        "authentication": "Cognito ID token supplied via environment variable",
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "agent_routing_verification": (
            "NOT_VERIFIED: deployed runtime response exposes only customer-facing reply"
        ),
        "tool_routing_verification": (
            "NOT_VERIFIED: deployed runtime response exposes only customer-facing reply"
        ),
        "total_elapsed_seconds": total_elapsed,
        "results": results,
    }

    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("\n" + "=" * 64)
    print(
        f"REMOTE SUMMARY: {passed}/{len(results)} PASS | "
        f"{failed} FAIL | {errors} ERROR"
    )
    print(f"Elapsed: {total_elapsed:.3f}s")
    print(f"Report: {args.output.resolve()}")
    print("=" * 64)

    return 0 if failed == 0 and errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
