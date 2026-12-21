import logging

import httpx
import pytest

from app.services import gemini
from app.services.ai_service import AIAgent

# conftest replaces parse_intent in every test, so keep the real one.
parse_intent = AIAgent.parse_intent
KEY = "very-secret-key"


@pytest.fixture()
def google(monkeypatch):
    """Answer Gemini calls with a fixed reply and record what was sent."""
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    sent = {}

    def answer(status=200, body=None, error=None):
        def post(url, **options):
            sent.update(url=url, **options)
            if error:
                raise error
            return httpx.Response(status, json=body, request=httpx.Request("POST", url))
        monkeypatch.setattr(gemini.httpx, "post", post)
        return sent
    return answer


def text_reply(text):
    return {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": text}]}}]}


def test_a_clear_message_is_parsed(google):
    sent = google(body=text_reply('{"intent": "query_patient", "data": {"patient_id": "PT1"}}'))
    assert parse_intent("Show PT1") == {"intent": "query_patient", "data": {"patient_id": "PT1"}}
    assert sent["headers"] == {"x-goog-api-key": KEY}
    assert KEY not in sent["url"]
    assert "gemini-3.5-flash-lite" in sent["url"]


def test_key_and_model_settings_are_cleaned(google, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", f' "{KEY}"\n')
    monkeypatch.setenv("GEMINI_MODEL", "another-model ")
    sent = google(body=text_reply("{}"))
    parse_intent("hi")
    assert sent["headers"] == {"x-goog-api-key": KEY}
    assert "/another-model:" in sent["url"]


@pytest.mark.parametrize("text", [
    "not json", "[]", "{}", '{"intent": "delete_everything", "data": {}}', '{"intent": ["x"]}', "",
])
def test_an_unusable_answer_is_unknown(google, text):
    google(body=text_reply(text))
    assert parse_intent("hi") == {"intent": "unknown", "data": {}}


def test_a_code_block_is_unwrapped(google):
    google(body=text_reply('```json\n{"intent": "record_vitals", "data": {"a": {"b": 1}}}\n```'))
    assert parse_intent("hi")["data"] == {"a": {"b": 1}}


@pytest.mark.parametrize("status, reason, code", [
    (400, "API_KEY_INVALID", "api_key_rejected"), (401, None, "api_key_rejected"), (403, None, "access_denied"),
    (404, None, "model_not_found"), (429, None, "quota_reached"), (400, None, "request_refused"), (503, None, "service_error"),
])
def test_failures_are_named_and_logged_without_secrets(google, caplog, status, reason, code):
    google(status, {"error": {"status": "X", "message": KEY, "details": [{"reason": reason}]}})
    with caplog.at_level(logging.INFO):
        assert parse_intent("patient John Doe") == {"intent": "ai_unavailable", "data": {}, "error": code}
    assert str(status) in caplog.text
    assert KEY not in caplog.text and "John Doe" not in caplog.text


def test_other_failures(google, monkeypatch):
    google(error=httpx.ConnectTimeout("x"))
    assert parse_intent("hi")["error"] == "unreachable"
    google(body={"candidates": []})
    assert parse_intent("hi")["error"] == "empty_reply"
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert parse_intent("hi")["error"] == "api_key_missing"


def test_the_nurse_is_told_that_nothing_was_saved(client, monkeypatch):
    monkeypatch.setattr(AIAgent, "parse_intent", staticmethod(
        lambda _m: {"intent": "ai_unavailable", "data": {}, "error": "api_key_rejected"}))
    body = client.post("/agent/message", json={"message": "hi", "user_id": "n"}).json()
    assert body["success"] is False and body["error"] == "api_key_rejected"
    assert "nothing was saved" in body["response"]
