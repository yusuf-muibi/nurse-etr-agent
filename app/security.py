import hmac
import os

from fastapi import HTTPException, Request


def check_webhook_secret(request: Request) -> None:
    """Reject requests that do not carry the shared secret.

    Authentication is enforced only when TELEX_WEBHOOK_SECRET is set, so existing
    deployments keep working until the secret is configured. Send the secret in the
    X-Webhook-Secret header or as a Bearer token.
    """
    secret = os.getenv("TELEX_WEBHOOK_SECRET")
    if not secret:
        return

    supplied = request.headers.get("x-webhook-secret")
    if not supplied:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            supplied = auth[7:]

    if not supplied or not hmac.compare_digest(supplied, secret):
        raise HTTPException(status_code=401, detail="Invalid or missing webhook secret")
