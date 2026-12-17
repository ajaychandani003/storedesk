import json
import os

import jwt
from jwt import PyJWKClient

REGION = os.environ["COGNITO_REGION"]
USER_POOL_ID = os.environ["COGNITO_USER_POOL_ID"]
CLIENT_ID = os.environ["COGNITO_APP_CLIENT_ID"]

ISSUER = (
    f"https://cognito-idp.{REGION}.amazonaws.com/{USER_POOL_ID}"
)
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"

jwks_client = PyJWKClient(JWKS_URL)


def get_header(headers, name):
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def verify_customer_token(headers):
    authorization = get_header(headers, "Authorization")

    if not authorization or not authorization.startswith("Bearer "):
        raise PermissionError("Bearer token required.")

    token = authorization[7:].strip()

    if not token:
        raise PermissionError("Bearer token required.")

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=ISSUER,
            audience=CLIENT_ID,
            options={
                "require": [
                    "exp",
                    "iat",
                    "iss",
                    "sub",
                    "aud",
                    "token_use",
                    "email",
                    "email_verified",
                ]
            },
        )

        if claims.get("token_use") != "id":
            raise ValueError("Expected a Cognito ID token.")

        if claims.get("email_verified") is not True:
            raise ValueError("Verified email is required.")

        email = claims.get("email")

        if not isinstance(email, str) or not email.strip():
            raise ValueError("Valid email is required.")

        return email.strip().lower()

    except Exception as exc:
        raise PermissionError("Invalid customer authentication.") from exc


def lambda_handler(event, context):
    gateway_request = event.get("mcp", {}).get("gatewayRequest", {})

    headers = gateway_request.get("headers", {})
    body = gateway_request.get("body", {})

    if not isinstance(headers, dict):
        raise PermissionError("Invalid request headers.")

    caller_email = verify_customer_token(headers)

    return {
        "interceptorOutputVersion": "1.0",
        "mcp": {
            "transformedGatewayRequest": {
                "headers": {
                    "x-customer-email": caller_email
                },
                "body": body,
            }
        },
    }
