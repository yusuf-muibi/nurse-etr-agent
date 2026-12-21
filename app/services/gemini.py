"""A small client for the Gemini REST API.

Failures are raised as GeminiError with a short code, so callers can tell a bad key from
a message the model did not understand. Neither the key nor the prompt is ever logged.
"""
import logging
import os

import httpx

logger = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class GeminiError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _setting(name: str, default: str = "") -> str:
    # Values pasted into a hosting dashboard often carry quotes or a line break.
    return (os.getenv(name) or default).strip().strip("\"'").strip()


def _error_code(response: httpx.Response) -> str:
    """Turn a Google error reply into one short code."""
    try:
        error = response.json().get("error", {})
        reasons = {d.get("reason") for d in error.get("details", []) if isinstance(d, dict)}
        status = error.get("status", "")
    except (ValueError, AttributeError):
        reasons, status = set(), ""
    logger.error("Gemini refused the request: HTTP %s %s %s", response.status_code, status,
                 " ".join(sorted(r for r in reasons if r)))
    if "API_KEY_INVALID" in reasons or response.status_code == 401:
        return "api_key_rejected"
    return {403: "access_denied", 404: "model_not_found", 429: "quota_reached"}.get(
        response.status_code, "service_error" if response.status_code >= 500 else "request_refused")


def generate_json(prompt: str) -> str:
    """Send a prompt and return the model's JSON text."""
    key = _setting("GEMINI_API_KEY")
    if not key:
        raise GeminiError("api_key_missing")
    try:
        response = httpx.post(
            URL.format(model=_setting("GEMINI_MODEL", DEFAULT_MODEL)),
            headers={"x-goog-api-key": key},
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=30.0,
        )
    except (httpx.HTTPError, UnicodeEncodeError) as error:
        logger.error("Gemini could not be reached (%s)", type(error).__name__)
        raise GeminiError("unreachable") from None
    if response.status_code != 200:
        raise GeminiError(_error_code(response))
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (ValueError, KeyError, IndexError, TypeError):
        logger.error("Gemini sent a reply without text")
        raise GeminiError("empty_reply") from None
