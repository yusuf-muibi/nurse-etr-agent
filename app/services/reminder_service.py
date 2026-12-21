import logging
import os
from datetime import datetime, timedelta

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import or_

from app.database import SessionLocal
from app.models.patient import Appointment, Medication
from app.services.dosing import following_dose

logger = logging.getLogger(__name__)
# httpx logs every address it calls, and the webhook address is a secret.
logging.getLogger("httpx").setLevel(logging.WARNING)

TIME_FORMAT = "%d %B %Y at %H:%M"


class ReminderService:
    """Sends reminders for due doses and coming appointments to a chat webhook.

    A reminder is marked as sent only after the webhook accepts it, so a failed
    delivery is tried again on the next check. Log lines carry record ids only,
    never patient details.
    """

    def __init__(self):
        self.webhook_url = os.getenv("REMINDER_WEBHOOK_URL")
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()

    def check_medication_reminders(self):
        if not self.webhook_url:
            return
        db = SessionLocal()
        try:
            now = datetime.utcnow()
            due = db.query(Medication).filter(
                Medication.is_active == 1,
                Medication.next_dose_time <= now + timedelta(minutes=15),
                or_(Medication.end_date.is_(None), Medication.end_date > now),
            ).all()
            for med in due:
                sent = self.send("Medication reminder", med.id, [
                    f"Patient: {med.patient.name} ({med.patient.patient_id})",
                    f"Medication: {med.medication_name} {med.dosage or ''}".rstrip(),
                    f"Route: {med.route or 'not recorded'}",
                    f"Due: {med.next_dose_time.strftime(TIME_FORMAT)} UTC",
                ])
                if sent:
                    med.next_dose_time = following_dose(med.next_dose_time, med.frequency, now)
                    db.commit()
        finally:
            db.close()

    def check_appointment_reminders(self):
        if not self.webhook_url:
            return
        db = SessionLocal()
        try:
            now = datetime.utcnow()
            upcoming = db.query(Appointment).filter(
                Appointment.is_completed == 0,
                Appointment.reminder_sent_at.is_(None),
                Appointment.appointment_datetime >= now,
                Appointment.appointment_datetime <= now + timedelta(hours=24),
            ).all()
            for apt in upcoming:
                lines = [
                    f"Patient: {apt.patient.name} ({apt.patient.patient_id})",
                    f"Type: {apt.appointment_type}",
                    f"Time: {apt.appointment_datetime.strftime(TIME_FORMAT)}",
                ]
                if apt.notes:
                    lines.append(f"Notes: {apt.notes}")
                if self.send("Appointment reminder", apt.id, lines):
                    apt.reminder_sent_at = now
                    db.commit()
        finally:
            db.close()

    def send(self, title: str, record_id: int, lines: list) -> bool:
        """Post one reminder. Returns True only when the webhook accepted it."""
        text = "\n".join([title, *lines])
        try:
            response = httpx.post(self.webhook_url, timeout=10.0, json={
                "event_name": title,
                "username": "Nurse ETR",
                "status": "success",
                "message": text,
                "text": text,
            })
            response.raise_for_status()
        except httpx.HTTPError as error:
            # The error text can contain the webhook address, which is a secret.
            logger.error("%s for record %s was not delivered (%s)", title, record_id, type(error).__name__)
            return False
        logger.info("%s for record %s delivered", title, record_id)
        return True

    def start(self):
        if not self.webhook_url:
            logger.warning("REMINDER_WEBHOOK_URL is not set, so reminders are switched off")
            return
        self.scheduler.add_job(self.check_medication_reminders, "interval", minutes=15,
                               id="medication_reminders", max_instances=1)
        self.scheduler.add_job(self.check_appointment_reminders, "interval", hours=1,
                               id="appointment_reminders", max_instances=1)
        logger.info("Reminder service started")
