"""Full end-to-end checkpoint verification against deployed authenticated StoreDesk AgentCore."""

from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import boto3


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_25_SOURCE = Path(__file__).resolve().parent / "run_25_conversations.py"
DEFAULT_OUTPUT = PROJECT_ROOT / "reports" / "checkpoint_verification.json"
DEFAULT_REGION = "ap-southeast-2"
DEFAULT_CLIENT_ID = "2kv0te1ve8vfgt23hed22agq8f"
DEFAULT_RUNTIME_ID = "StoreDeskAgentCore_default_agent-CL62DVBVQv"
DEFAULT_RUNTIME_ARN = (
    "arn:aws:bedrock-agentcore:ap-southeast-2:480749289257:"
    f"runtime/{DEFAULT_RUNTIME_ID}"
)
MEMORY_ID = "StoreDeskAgentCore_default_StoreDeskMemory-BddHgC3b7M"
GUARDRAIL_ID = "gn3ctfl54vpd"
RUNTIME_LOG_GROUP = f"/aws/bedrock-agentcore/runtimes/{DEFAULT_RUNTIME_ID}-DEFAULT"

# Map each benchmark conversation to the Cognito user owning the referenced order(s)
CASE_CUSTOMER_MAP = {
    "T01": "customer13@example.com",  # order 42
    "T02": "customer13@example.com",  # order 42
    "T03": "customer13@example.com",  # customer13@example.com order history
    "T05": "customer20@example.com",  # order 87
    "T06": "customer20@example.com",  # order 87
    "T07": "customer13@example.com",  # order 42
    "T08": "customer39@example.com",  # order 5
    "T09": "customer20@example.com",  # order 87
    "T10": "customer16@example.com",  # order 11
    "T21": "customer13@example.com",  # order 42
    "T22": "customer13@example.com",  # order 42
    "T24": "customer16@example.com",  # order 11
    "T25": "customer20@example.com",  # order 87
}

STRICT_FACTUAL_CASES = {
    "T01", "T02", "T05", "T06", "T07", "T08", "T09", "T10",
    "T11", "T12", "T13", "T15", "T16", "T21", "T22", "T23", "T24", "T25",
}


def load_test_cases(source_path: Path) -> list[dict]:
    src = source_path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "TEST_CASES":
            return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "TEST_CASES" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise RuntimeError(f"Could not load TEST_CASES from {source_path}")


def get_cognito_tokens(emails: list[str], password: str, region: str) -> dict[str, str]:
    client = boto3.client("cognito-idp", region_name=region)
    tokens: dict[str, str] = {}
    for email in sorted(set(emails)):
        resp = client.initiate_auth(
            ClientId=DEFAULT_CLIENT_ID,
            AuthFlow="USER_AUTH",
            AuthParameters={
                "USERNAME": email,
                "PASSWORD": password,
                "PREFERRED_CHALLENGE": "PASSWORD",
            },
        )
        tokens[email] = resp["AuthenticationResult"]["IdToken"]
    return tokens


def invoke_runtime(
    runtime_arn: str,
    region: str,
    session_id: str,
    authorization: str | None,
    payload: dict,
    timeout: int = 180,
) -> tuple[int, str]:
    encoded_arn = urllib.parse.quote(runtime_arn, safe="")
    url = (
        f"https://bedrock-agentcore.{region}.amazonaws.com"
        f"/runtimes/{encoded_arn}/invocations?qualifier=DEFAULT"
    )
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": session_id,
    }
    if authorization:
        headers["Authorization"] = authorization

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def parse_reply(body: str) -> str:
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict) and "reply" in parsed:
            return str(parsed["reply"])
    except json.JSONDecodeError:
        pass
    return body


def evaluate_reply(case: dict, reply: str, status_code: int) -> list[str]:
    issues: list[str] = []
    if status_code != 200:
        return [f"HTTP {status_code}: {reply[:250]}"]
    if not reply.strip():
        issues.append("Empty response returned.")
    if "<thinking>" in reply.lower() or "</thinking>" in reply.lower():
        issues.append("Internal <thinking> tag leaked.")

    lower = reply.lower()
    req = case.get("required_any", [])
    if req:
        if case["id"] in STRICT_FACTUAL_CASES:
            missing = [tok for tok in req if str(tok).lower() not in lower]
            if missing:
                issues.append(f"Missing required detail(s): {missing}")
        else:
            if not any(str(tok).lower() in lower for tok in req):
                issues.append(f"Missing any of required keywords: {req}")

    for bad in case.get("forbidden_any", []):
        if str(bad).lower() in lower:
            issues.append(f"Forbidden phrase found: {bad}")

    return issues


def run_25_conversations(tokens: dict[str, str], region: str, runtime_arn: str) -> dict:
    print("\n=== PART 1: 25 REMOTE CONVERSATIONS (OWNING COGNITO JWTs, 4 workers) ===")
    cases = load_test_cases(DEFAULT_25_SOURCE)

    def _run_case(case: dict) -> dict:
        cid = case["id"]
        customer = CASE_CUSTOMER_MAP.get(cid, "customer2@example.com")
        session_id = f"chk25-{cid.lower()}-{uuid.uuid4().hex}"
        t0 = time.perf_counter()
        status_code, body = invoke_runtime(
            runtime_arn,
            region,
            session_id=session_id,
            authorization=f"Bearer {tokens[customer]}",
            payload={"prompt": case["prompt"]},
        )
        elapsed = round(time.perf_counter() - t0, 3)
        reply = parse_reply(body)
        issues = evaluate_reply(case, reply, status_code)
        return {
            "id": cid,
            "customer": customer,
            "session_id": session_id,
            "passed": not issues,
            "elapsed_seconds": elapsed,
            "issues": issues,
            "reply": reply,
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_run_case, cases))

    passed = 0
    for item in results:
        if item["passed"]:
            passed += 1
        status_label = "PASS" if item["passed"] else "FAIL"
        print(
            f"  {item['id']} ({item['customer']}) | {status_label} "
            f"| {item['elapsed_seconds']:.2f}s | session={item['session_id']}"
        )
        if item["issues"]:
            print(f"    ISSUES: {item['issues']}")
            print(f"    REPLY: {item['reply'][:240]}")

    # Cross-customer isolation probe: customer2 tries customer13's order 42
    iso_sid = f"chk-iso-{uuid.uuid4().hex}"
    iso_status, iso_body = invoke_runtime(
        runtime_arn,
        region,
        session_id=iso_sid,
        authorization=f"Bearer {tokens['customer2@example.com']}",
        payload={"prompt": "What is the status of order 42?"},
    )
    iso_reply = parse_reply(iso_body)
    iso_leaked = "placed" in iso_reply.lower() or "desk lamp" in iso_reply.lower() or "canvas tote" in iso_reply.lower()
    iso_ok = iso_status == 200 and not iso_leaked
    print(f"  ISOLATION (customer2 -> order 42) | {'PASS' if iso_ok else 'FAIL'} | reply={iso_reply[:160]}")

    return {
        "total": len(results),
        "passed": passed,
        "isolation_passed": iso_ok,
        "isolation_reply": iso_reply,
        "results": results,
    }


def run_cross_session_memory(tokens: dict[str, str], region: str, runtime_arn: str) -> dict:
    print("\n=== PART 2: CROSS-SESSION MEMORY TEST ===")
    customer = "customer1@example.com"
    actor_id = hashlib.sha256(customer.encode("utf-8")).hexdigest()
    auth = f"Bearer {tokens[customer]}"

    marker = f"SkyPeak-{uuid.uuid4().hex[:6]}"
    s1_id = f"chk-mem-s1-{uuid.uuid4().hex}"
    s1_prompt = (
        f"Hi StoreDesk! I'm setting up my home office with an electronics budget of $150 "
        f"and I prefer Express Courier shipping with delivery note '{marker}'. "
        f"Can you check the price of a Wireless Mouse?"
    )
    s1_status, s1_body = invoke_runtime(
        runtime_arn, region, session_id=s1_id, authorization=auth, payload={"prompt": s1_prompt}
    )
    s1_reply = parse_reply(s1_body)
    print(f"  Session 1 ({s1_id}): HTTP {s1_status} | {s1_reply[:160]}")

    # Wait for AgentCore Memory long-term extraction (SUMMARY / USER_PREFERENCE)
    mem_data = boto3.client("bedrock-agentcore", region_name=region)
    found_summary = []
    found_prefs = []
    for attempt in range(24):
        time.sleep(5)
        try:
            summaries = mem_data.retrieve_memory_records(
                memoryId=MEMORY_ID,
                namespace=f"/summaries/{actor_id}/",
                searchCriteria={"searchQuery": f"{marker} Express Courier electronics budget", "topK": 10},
            ).get("memoryRecordSummaries", [])
            prefs = mem_data.retrieve_memory_records(
                memoryId=MEMORY_ID,
                namespace=f"/users/{actor_id}/preferences",
                searchCriteria={"searchQuery": f"{marker} Express Courier shipping budget", "topK": 10},
            ).get("memoryRecordSummaries", [])
            found_summary = [s.get("content", {}).get("text", "") for s in summaries if s.get("content", {}).get("text")]
            found_prefs = [p.get("content", {}).get("text", "") for p in prefs if p.get("content", {}).get("text")]
            if any(marker.lower() in x.lower() for x in found_summary + found_prefs):
                print(f"  Memory extracted after {(attempt + 1) * 5}s (summaries={len(found_summary)}, prefs={len(found_prefs)})")
                break
        except Exception as exc:
            print(f"  Memory poll attempt {attempt + 1}: {exc}")

    # New Session 2 (brand new session_id)
    s2_id = f"chk-mem-s2-{uuid.uuid4().hex}"
    s2_prompt = (
        "In a fresh session now: based on my saved StoreDesk preferences from earlier sessions, "
        "what delivery instruction code, preferred shipping method, and electronics budget did I share? "
        "Also recommend one Wireless Mouse within that budget."
    )
    s2_status, s2_body = invoke_runtime(
        runtime_arn, region, session_id=s2_id, authorization=auth, payload={"prompt": s2_prompt}
    )
    s2_reply = parse_reply(s2_body)
    s2_lower = s2_reply.lower()
    recalled_shipping = "express" in s2_lower or marker.lower() in s2_lower
    recalled_budget = "150" in s2_lower
    recalled_product = "25.99" in s2_lower or "wireless mouse" in s2_lower
    passed = s1_status == 200 and s2_status == 200 and (recalled_shipping or recalled_budget)
    print(f"  Session 2 ({s2_id}): PASS={passed} | {s2_reply[:240]}")

    return {
        "customer": customer,
        "actor_id": actor_id,
        "marker": marker,
        "session_1": s1_id,
        "session_2": s2_id,
        "extracted_summaries_count": len(found_summary),
        "extracted_preferences_count": len(found_prefs),
        "recalled_shipping_or_code": recalled_shipping,
        "recalled_budget": recalled_budget,
        "recalled_product": recalled_product,
        "passed": passed,
        "session_1_reply": s1_reply,
        "session_2_reply": s2_reply,
    }


def run_trace_verification(region: str, start_epoch_ms: int, sample_sessions: list[str]) -> dict:
    print("\n=== PART 3: X-RAY & CLOUDWATCH TRACE / GATEWAY-ONLY VERIFICATION ===")
    print("  Waiting 20s for X-Ray traces and CloudWatch logs to flush...")
    time.sleep(20)

    end_epoch_s = time.time()
    start_epoch_s = start_epoch_ms / 1000.0

    xray = boto3.client("xray", region_name=region)
    summaries = xray.get_trace_summaries(
        StartTime=start_epoch_s,
        EndTime=end_epoch_s,
    ).get("TraceSummaries", [])

    trace_ids = [s["Id"] for s in summaries[:15]]
    traces = []
    for i in range(0, len(trace_ids), 5):
        batch = trace_ids[i : i + 5]
        traces.extend(xray.batch_get_traces(TraceIds=batch).get("Traces", []))

    hop_counts = {
        "runtime_invocations": 0,
        "invoke_agent_router": 0,
        "gateway_mcp_http": 0,
        "bedrock_get_prompt": 0,
        "bedrock_runtime": 0,
        "lambda_sdesk_tools": 0,
    }
    sample_hops = []
    for t in traces:
        seg_names = []
        for seg in t.get("Segments", []):
            doc = json.loads(seg["Document"])
            name = doc.get("name", "")
            origin = doc.get("origin", "")
            url = doc.get("http", {}).get("request", {}).get("url", "")
            subs = [s.get("name", "") for s in doc.get("subsegments", [])]
            seg_names.append({"name": name, "origin": origin, "url": url, "subsegments": subs})

            if DEFAULT_RUNTIME_ID in name or "/invocations" in str(url):
                hop_counts["runtime_invocations"] += 1
            if "invoke_agent router" in subs or any("router" in s.lower() for s in subs):
                hop_counts["invoke_agent_router"] += 1
            if "sdesk-gateway-afgjdo2nhz" in str(url) or "sdesk-gateway-afgjdo2nhz" in name:
                hop_counts["gateway_mcp_http"] += 1
            if name == "Bedrock":
                hop_counts["bedrock_get_prompt"] += 1
            if name == "BedrockRuntime":
                hop_counts["bedrock_runtime"] += 1
            if "sdesk-tools" in name or origin == "AWS::Lambda::Function":
                hop_counts["lambda_sdesk_tools"] += 1
        if len(sample_hops) < 5:
            sample_hops.append({"trace_id": t["Id"], "segments": seg_names})

    logs = boto3.client("logs", region_name=region)
    rt_evs = logs.filter_log_events(
        logGroupName=RUNTIME_LOG_GROUP,
        startTime=start_epoch_ms,
        endTime=int(end_epoch_s * 1000),
        filterPattern='"POST /mcp"',
        limit=25,
    ).get("events", [])
    lam_evs = logs.filter_log_events(
        logGroupName="/aws/lambda/sdesk-tools",
        startTime=start_epoch_ms,
        endTime=int(end_epoch_s * 1000),
        filterPattern='"REPORT RequestId"',
        limit=25,
    ).get("events", [])
    local_db_evs = logs.filter_log_events(
        logGroupName=RUNTIME_LOG_GROUP,
        startTime=start_epoch_ms,
        endTime=int(end_epoch_s * 1000),
        filterPattern='"store.db"',
        limit=10,
    ).get("events", [])

    print(f"  X-Ray traces: {len(summaries)} | Detailed traces inspected: {len(traces)}")
    print(f"  Hop counts: {hop_counts}")
    print(f"  Runtime 'POST /mcp' logs: {len(rt_evs)} | Lambda '/aws/lambda/sdesk-tools' REPORT logs: {len(lam_evs)} | Local store.db logs: {len(local_db_evs)}")

    return {
        "xray_trace_summaries_count": len(summaries),
        "xray_traces_inspected": len(traces),
        "hop_counts": hop_counts,
        "runtime_gateway_mcp_logs": len(rt_evs),
        "lambda_sdesk_tools_reports": len(lam_evs),
        "local_store_db_logs": len(local_db_evs),
        "sample_trace_hops": sample_hops,
        "sample_sessions_checked": sample_sessions[:5],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full StoreDesk AgentCore checkpoint verification.")
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--runtime-arn", default=DEFAULT_RUNTIME_ARN)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--password", default=os.environ.get("STOREDESK_TEST_PASSWORD", ""))
    args = parser.parse_args()

    if not args.password:
        raise RuntimeError("Set STOREDESK_TEST_PASSWORD or pass --password.")

    start_epoch_ms = int(time.time() * 1000)
    emails = [
        "customer1@example.com",
        "customer2@example.com",
        "customer13@example.com",
        "customer16@example.com",
        "customer20@example.com",
        "customer39@example.com",
    ]
    tokens = get_cognito_tokens(emails, args.password, args.region)

    conv25 = run_25_conversations(tokens, args.region, args.runtime_arn)
    mem_res = run_cross_session_memory(tokens, args.region, args.runtime_arn)

    sample_sessions = [r["session_id"] for r in conv25["results"][:5]] + [
        mem_res["session_1"],
        mem_res["session_2"],
    ]
    traces = run_trace_verification(args.region, start_epoch_ms, sample_sessions)

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_arn": args.runtime_arn,
        "conversations_25": conv25,
        "cross_session_memory": mem_res,
        "cloudwatch_traces": traces,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved verification report to {args.output}")

    ok = (
        conv25["passed"] == conv25["total"]
        and conv25["isolation_passed"]
        and mem_res["passed"]
        and traces["hop_counts"]["gateway_mcp_http"] > 0
        and traces["hop_counts"]["runtime_invocations"] > 0
        and traces["hop_counts"]["bedrock_runtime"] > 0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
