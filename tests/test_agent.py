from app.services.ai_service import AIAgent


def register_patient(say):
    body = say("register_patient", {"name": "John Doe", "age": 45, "gender": "male"}).json()
    return body["data"]["patient_id"]


def test_health_and_root(client):
    assert client.get("/agent/health").json()["status"] == "healthy"
    assert client.get("/").json()["status"] == "operational"


def test_register_patient(say):
    body = say("register_patient", {"name": "John Doe", "age": 45, "gender": "male"}).json()
    assert body["success"] is True
    assert body["intent"] == "register_patient"
    assert body["data"]["patient_id"].startswith("PT")
    assert "John Doe" in body["response"]


def test_record_vitals_for_a_registered_patient(say):
    pid = register_patient(say)
    body = say("record_vitals", {"patient_id": pid, "blood_pressure": "120/80", "temperature": 37.2, "pulse": 75}).json()
    assert body["success"] is True
    assert body["data"]["vitals"]["blood_pressure"] == "120/80"


def test_vitals_for_unknown_patient_fail_cleanly(say):
    body = say("record_vitals", {"patient_id": "PT0000", "pulse": 70}).json()
    assert body["success"] is False


def test_diagnosis_and_medication(say):
    pid = register_patient(say)
    diagnosis = say("add_diagnosis", {"patient_id": pid, "doctor_name": "Dr Smith", "diagnosis": "hypertension"}).json()
    assert diagnosis["success"] is True
    medication = say("prescribe_medication", {
        "patient_id": pid, "medication_name": "amoxicillin", "dosage": "500mg", "frequency": "three times daily",
    }).json()
    assert medication["success"] is True
    assert medication["data"]["medication_name"] == "amoxicillin"


def test_schedule_appointment_parses_the_time(say):
    pid = register_patient(say)
    body = say("schedule_appointment", {"patient_id": pid, "appointment_type": "follow up", "time": "2030-05-01 14:00"}).json()
    assert body["success"] is True
    assert "May 01, 2030" in body["data"]["appointment_datetime"]


def test_query_patient_returns_the_full_record(say):
    pid = register_patient(say)
    say("add_diagnosis", {"patient_id": pid, "doctor_name": "Dr Smith", "diagnosis": "hypertension"})
    body = say("query_patient", {"patient_id": pid}).json()
    assert body["success"] is True
    assert "hypertension" in str(body["data"])


def test_empty_message_is_rejected_politely(client):
    body = client.post("/agent/message", json={"message": "   ", "user_id": "nurse1"}).json()
    assert body["response"] == "Please provide a message."


def test_unknown_intent_does_not_succeed(say):
    body = say("unknown").json()
    assert body["success"] is False


def test_errors_do_not_leak_internals(client, monkeypatch):
    def boom(_m):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(AIAgent, "parse_intent", staticmethod(boom))
    body = client.post("/agent/message", json={"message": "hi", "user_id": "nurse1"}).json()
    assert body["success"] is False
    assert "secret internal detail" not in str(body)


def test_root_post_handles_telex_style_payloads(client, monkeypatch):
    monkeypatch.setattr(AIAgent, "parse_intent", staticmethod(lambda _m: {"intent": "register_patient", "data": {"name": "Jane Roe"}}))
    body = client.post("/", json={"data": {"text": "new patient Jane Roe"}, "sender_id": "u1"}).json()
    assert body["success"] is True
    assert body["user_id"] == "u1"


def test_root_post_without_message(client):
    body = client.post("/", json={"foo": "bar"}).json()
    assert body["error"] == "No message found"


def test_webhook_secret_is_enforced_when_configured(client, monkeypatch):
    monkeypatch.setenv("TELEX_WEBHOOK_SECRET", "s3cret")
    payload = {"message": "hello", "user_id": "u1"}
    assert client.post("/agent/message", json=payload).status_code == 401
    assert client.post("/agent/message", json=payload, headers={"X-Webhook-Secret": "wrong"}).status_code == 401
    assert client.post("/agent/message", json=payload, headers={"X-Webhook-Secret": "s3cret"}).status_code == 200
    assert client.post("/agent/message", json=payload, headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.post("/", json=payload).status_code == 401


def test_webhook_secret_is_optional(client):
    assert client.post("/agent/message", json={"message": "hello", "user_id": "u1"}).status_code == 200
