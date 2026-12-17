import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.agents.router import create_router
from app.gateway_auth import (
    COGNITO_CLIENT_ID,
    COGNITO_ISSUER,
    extract_cognito_groups,
    is_staff_caller,
)
from app.runtime import invoke_storedesk


def _make_jwt(claims: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').decode("ascii").rstrip("=")
    body = (
        base64.urlsafe_b64encode(json.dumps(claims).encode("utf-8"))
        .decode("ascii")
        .rstrip("=")
    )
    return f"Bearer {header}.{body}.sig"


class TestInsightsStaffAccess(unittest.TestCase):
    def test_is_staff_caller_true_only_for_staff_group_and_matching_issuer(self):
        staff_token = _make_jwt(
            {
                "iss": COGNITO_ISSUER,
                "aud": COGNITO_CLIENT_ID,
                "cognito:groups": ["staff"],
                "email": "staff1@example.com",
            }
        )
        customer_token = _make_jwt(
            {
                "iss": COGNITO_ISSUER,
                "aud": COGNITO_CLIENT_ID,
                "email": "customer1@example.com",
            }
        )
        other_group_token = _make_jwt(
            {
                "iss": COGNITO_ISSUER,
                "aud": COGNITO_CLIENT_ID,
                "cognito:groups": ["customers"],
            }
        )
        wrong_issuer_token = _make_jwt(
            {
                "iss": "https://evil.example.com",
                "aud": COGNITO_CLIENT_ID,
                "cognito:groups": ["staff"],
            }
        )

        self.assertEqual(extract_cognito_groups(staff_token), ["staff"])
        self.assertTrue(is_staff_caller(staff_token))
        self.assertFalse(is_staff_caller(customer_token))
        self.assertFalse(is_staff_caller(other_group_token))
        self.assertFalse(is_staff_caller(wrong_issuer_token))
        self.assertFalse(is_staff_caller(None))
        self.assertFalse(is_staff_caller("Bearer invalid"))

    def test_router_exposes_insights_agent_only_when_enabled(self):
        with (
            patch("app.agents.router.load_router_system_prompt", return_value="ROUTER PROMPT"),
            patch("app.agents.router.create_bedrock_model", return_value=SimpleNamespace(stateful=False)),
            patch("app.agents.router.configure_observability"),
        ):
            customer_router = create_router(
                authorization="Bearer tok",
                include_insights=False,
            )
            staff_router = create_router(
                authorization="Bearer tok",
                include_insights=True,
            )

        self.assertNotIn("insights_agent", customer_router.tool_names)
        self.assertNotIn("insights_agent", customer_router.system_prompt)
        self.assertIn("insights_agent", staff_router.tool_names)
        self.assertIn("insights_agent", staff_router.system_prompt)

    def test_invoke_storedesk_blocks_non_staff_csv_and_passes_staff_flag(self):
        customer_token = _make_jwt(
            {
                "iss": COGNITO_ISSUER,
                "aud": COGNITO_CLIENT_ID,
                "email": "customer1@example.com",
            }
        )
        staff_token = _make_jwt(
            {
                "iss": COGNITO_ISSUER,
                "aud": COGNITO_CLIENT_ID,
                "cognito:groups": ["staff"],
                "email": "staff1@example.com",
            }
        )

        # Non-staff sending csv_data must be rejected even if payload spoofs gateway_authorization.
        non_staff_ctx = SimpleNamespace(
            session_id="test-session-nonstaff-1234567890123456",
            request_headers={"Authorization": customer_token},
        )
        with self.assertRaises(PermissionError):
            invoke_storedesk(
                {
                    "prompt": "Analyze returns",
                    "csv_data": "order_id,status\n1,returned",
                    "gateway_authorization": staff_token,
                },
                non_staff_ctx,
            )

        # Non-staff normal query runs with include_insights=False.
        with patch("app.runtime.run_router", return_value="Customer reply") as mock_router:
            res = invoke_storedesk({"prompt": "Hello"}, non_staff_ctx)
            self.assertEqual(res, {"reply": "Customer reply"})
            self.assertFalse(mock_router.call_args.kwargs["include_insights"])

        # Staff query runs with include_insights=True.
        staff_ctx = SimpleNamespace(
            session_id="test-session-staff-1234567890123456789",
            request_headers={"Authorization": staff_token},
        )
        with patch("app.runtime.run_router", return_value="Staff reply") as mock_router:
            res = invoke_storedesk(
                {"prompt": "Returns last month", "csv_data": "order_id,status\n1,returned"},
                staff_ctx,
            )
            self.assertEqual(res, {"reply": "Staff reply"})
            self.assertTrue(mock_router.call_args.kwargs["include_insights"])


if __name__ == "__main__":
    unittest.main()
