import base64
from contextvars import ContextVar
import json
import os

_authorization = ContextVar("gateway_authorization", default=None)

COGNITO_ISSUER = os.getenv(
    "STOREDESK_COGNITO_ISSUER",
    "https://cognito-idp.ap-southeast-2.amazonaws.com/ap-southeast-2_H947VdTfp",
).strip()
COGNITO_CLIENT_ID = os.getenv(
    "STOREDESK_COGNITO_CLIENT_ID",
    "2kv0te1ve8vfgt23hed22agq8f",
).strip()
STAFF_GROUP_NAME = os.getenv("STOREDESK_STAFF_GROUP", "staff").strip() or "staff"


def set_authorization(value):
    return _authorization.set(value)


def reset_authorization(token):
    _authorization.reset(token)


def gateway_headers():
    value = _authorization.get()
    if not value:
        raise RuntimeError("Authenticated customer token is missing.")
    return {"Authorization": value}


def _decode_jwt_claims(authorization: str | None) -> dict | None:
    """Decode claims from an AgentCore-validated Bearer JWT without leaking secrets."""
    if not isinstance(authorization, str) or not authorization.strip():
        return None
    token = authorization.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if len(parts) != 3 or not parts[1]:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        claims = json.loads(decoded)
    except Exception:
        return None
    return claims if isinstance(claims, dict) else None


def extract_cognito_groups(authorization: str | None) -> list[str]:
    """Return cognito:groups from a validated Cognito JWT matching our pool and client."""
    claims = _decode_jwt_claims(authorization)
    if not claims:
        return []
    if COGNITO_ISSUER and claims.get("iss") != COGNITO_ISSUER:
        return []
    audience = claims.get("aud") or claims.get("client_id")
    if COGNITO_CLIENT_ID and audience != COGNITO_CLIENT_ID:
        return []
    groups = claims.get("cognito:groups")
    if not isinstance(groups, list):
        return []
    return [str(group) for group in groups if isinstance(group, str)]


def is_staff_caller(authorization: str | None) -> bool:
    """Return True only when the validated JWT places the caller in the 'staff' group."""
    return STAFF_GROUP_NAME in extract_cognito_groups(authorization)


def extract_caller_email(authorization: str | None) -> str | None:
    """Return normalized caller email from JWT claims when present."""
    claims = _decode_jwt_claims(authorization)
    if not claims:
        return None
    email = claims.get("email")
    if isinstance(email, str) and email.strip():
        return email.strip().lower()
    return None
