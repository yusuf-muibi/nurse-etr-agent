import os
import tempfile

# The app reads its settings when it is imported, so set them first.
_db_file = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_file}"
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ.pop("TELEX_WEBHOOK_SECRET", None)
os.environ.pop("REMINDER_WEBHOOK_URL", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_service import AIAgent  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(autouse=True)
def no_real_ai_calls(monkeypatch):
    """Tests must never reach the Gemini API."""
    monkeypatch.setattr(AIAgent, "parse_intent", staticmethod(lambda _m: {"intent": "unknown", "data": {}}))


@pytest.fixture()
def client():
    # Not used as a context manager, so the reminder scheduler is not started.
    return TestClient(app)


@pytest.fixture()
def say(monkeypatch, client):
    """Send a message to the agent with the AI intent parser replaced by a fixed answer."""
    def _say(intent, data=None, message="test message"):
        monkeypatch.setattr(AIAgent, "parse_intent", staticmethod(lambda _m: {"intent": intent, "data": data or {}}))
        return client.post("/agent/message", json={"message": message, "user_id": "nurse1"})
    return _say
