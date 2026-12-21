import logging
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import inspect, text

from app.database import SessionLocal, add_missing_columns, engine
from app.models.patient import Appointment, Medication, Patient
from app.services import reminder_service
from app.services.dosing import dose_interval, following_dose

HOOK = "https://chat.example/hooks/very-secret"


@pytest.mark.parametrize("frequency, hours", [
    ("once daily", 24), ("daily", 24), ("every day", 24),
    ("twice daily", 12), ("Twice a day", 12), ("two times daily", 12), ("b.d.", 12),
    ("three times daily", 8), ("3 times a day", 8), ("thrice daily", 8), ("3x daily", 8), ("TDS", 8),
    ("four times daily", 6), ("qid", 6),
    ("every 6 hours", 6), ("every eight hours", 8), ("every 4 hours", 4), ("q12h", 12), ("8 hourly", None),
])
def test_dose_interval(frequency, hours):
    assert dose_interval(frequency) == (timedelta(hours=hours) if hours else None)


@pytest.mark.parametrize("frequency", [
    None, "", "as needed", "every 6 hours as needed", "once", "once weekly", "twice a week",
    "every other day", "every 0 hours", "0 times daily", "with food",
])
def test_unclear_frequency_is_never_guessed(frequency):
    assert dose_interval(frequency) is None


def test_following_dose_keeps_the_timetable_and_skips_the_past():
    due = datetime(2026, 12, 21, 8)
    assert following_dose(due, "every 8 hours", datetime(2026, 12, 21, 8, 10)) == datetime(2026, 12, 21, 16)
    assert following_dose(due, "every 8 hours", datetime(2026, 12, 22, 9)) == datetime(2026, 12, 22, 16)


@pytest.fixture()
def chat(monkeypatch):
    """A fake webhook. Set chat.status to make it fail."""
    class Chat:
        status = 200
        messages = []

        def post(self, url, json, timeout):
            assert url == HOOK
            if self.status == 200:
                self.messages.append(json["text"])
            return httpx.Response(self.status, request=httpx.Request("POST", url))
    fake = Chat()
    fake.messages = []
    monkeypatch.setenv("REMINDER_WEBHOOK_URL", HOOK)
    monkeypatch.setattr(reminder_service.httpx, "post", fake.post)
    return fake


@pytest.fixture()
def service():
    made = []

    def make():
        made.append(reminder_service.ReminderService())
        return made[-1]
    yield make
    for s in made:
        s.scheduler.shutdown(wait=False)


def add(record):
    db = SessionLocal()
    patient = Patient(patient_id="PT1234", name="John Doe")
    db.add(patient)
    db.flush()
    record.patient_id = patient.id
    db.add(record)
    db.commit()
    db.close()


def only(model):
    db = SessionLocal()
    try:
        return db.query(model).one()
    finally:
        db.close()


def medication(**extra):
    return Medication(medication_name="amoxicillin", dosage="500mg", route="oral", frequency="every 8 hours",
                      next_dose_time=datetime.utcnow() + timedelta(minutes=5), **extra)


def test_due_dose_is_sent_once_and_moves_on(chat, service):
    add(medication())
    before = only(Medication).next_dose_time
    s = service()
    s.check_medication_reminders()
    s.check_medication_reminders()
    assert len(chat.messages) == 1
    assert "amoxicillin 500mg" in chat.messages[0]
    assert only(Medication).next_dose_time == before + timedelta(hours=8)


def test_failed_delivery_is_tried_again(chat, service):
    add(medication())
    s = service()
    chat.status = 500
    s.check_medication_reminders()
    assert chat.messages == []
    chat.status = 200
    s.check_medication_reminders()
    assert len(chat.messages) == 1


def test_finished_course_gets_no_reminder(chat, service):
    add(medication(end_date=datetime.utcnow() - timedelta(days=1)))
    service().check_medication_reminders()
    assert chat.messages == []


def test_appointment_reminder_is_sent_once(chat, service):
    add(Appointment(appointment_type="checkup", appointment_datetime=datetime.utcnow() + timedelta(hours=3)))
    s = service()
    s.check_appointment_reminders()
    s.check_appointment_reminders()
    assert len(chat.messages) == 1


def test_nothing_is_consumed_while_reminders_are_off(service):
    add(medication())
    before = only(Medication).next_dose_time
    service().check_medication_reminders()
    assert only(Medication).next_dose_time == before


@pytest.mark.parametrize("status", [200, 500])
def test_logs_hold_no_patient_details_or_webhook_address(chat, service, caplog, status):
    caplog.set_level(logging.INFO)
    chat.status = status
    add(medication())
    service().check_medication_reminders()
    assert "record 1" in caplog.text
    for secret in ("John Doe", "PT1234", "amoxicillin", "very-secret"):
        assert secret not in caplog.text


@pytest.mark.parametrize("frequency, hook, expected", [
    ("three times daily", HOOK, "Reminders are set"),
    ("three times daily", None, "switched off"),
    ("as needed", HOOK, "No reminder was set"),
])
def test_the_nurse_is_told_the_truth_about_reminders(say, monkeypatch, frequency, hook, expected):
    if hook:
        monkeypatch.setenv("REMINDER_WEBHOOK_URL", hook)
    pid = say("register_patient", {"name": "John Doe"}).json()["data"]["patient_id"]
    body = say("prescribe_medication", {"patient_id": pid, "medication_name": "x", "dosage": "1", "frequency": frequency}).json()
    assert expected in body["response"]


def test_an_older_database_gets_the_new_column():
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE appointments DROP COLUMN reminder_sent_at"))
    add_missing_columns()
    add_missing_columns()
    assert "reminder_sent_at" in {c["name"] for c in inspect(engine).get_columns("appointments")}
