import os

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Request
import logging
from sqlalchemy.orm import Session
from app.database import get_db
from app.security import check_webhook_secret
from app.services.ai_service import AIAgent
from app.services.patient_service import PatientService
from app.models.schemas import TelexMessage
from datetime import datetime, timedelta
import dateparser
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["Agent"])

class MessageRequest(BaseModel):
    message: str
    user_id: str

def reminder_state(has_schedule: bool) -> str:
    """What the nurse can expect: "on", "off" (no webhook) or "unclear" (frequency not understood)."""
    if not has_schedule:
        return "unclear"
    return "on" if os.getenv("REMINDER_WEBHOOK_URL") else "off"


@router.post("/message", dependencies=[Depends(check_webhook_secret)])
async def process_message(data: MessageRequest, db: Session = Depends(get_db)):
    """
    Process incoming messages from Telex
    """
    try:
        message = data.message.strip()
        user_id = data.user_id
        
        # Log the request without its content, which can contain patient information
        logger.info("Received message from %s (%d characters)", user_id, len(message))
        
        if not message:
            return {
                "response": "Please provide a message.",
                "text": "Please provide a message.",
                "message": "Please provide a message.",
                "content": "Please provide a message."
            }
        
        # Parse intent using AI
        parsed = await run_in_threadpool(AIAgent.parse_intent, message)
        intent = parsed.get('intent')
        data_dict = parsed.get('data', {})
        
        logger.info("Detected intent: %s", intent)
        
        response_text = ""
        success = False
        response_data = {}
        
        # Handle different intents
        if intent == "register_patient":
            patient = PatientService.create_patient(db, data_dict)
            if patient:
                success = True
                response_data = {
                    'patient_id': patient.patient_id,
                    'name': patient.name
                }
        
        elif intent == "record_vitals":
            vitals = PatientService.record_vitals(db, data_dict)
            if vitals:
                success = True
                response_data = {
                    'patient_id': data_dict.get('patient_id'),
                    'vitals': {
                        'blood_pressure': vitals.blood_pressure,
                        'temperature': vitals.temperature,
                        'pulse': vitals.pulse,
                        'respiratory_rate': vitals.respiratory_rate,
                        'oxygen_saturation': vitals.oxygen_saturation
                    }
                }
        
        elif intent == "add_diagnosis":
            diagnosis = PatientService.add_diagnosis(db, data_dict)
            if diagnosis:
                success = True
                response_data = {
                    'patient_id': data_dict.get('patient_id'),
                    'doctor_name': diagnosis.doctor_name,
                    'diagnosis': diagnosis.diagnosis
                }
        
        elif intent == "prescribe_medication":
            medication = PatientService.prescribe_medication(db, data_dict)
            if medication:
                success = True
                response_data = {
                    'patient_id': data_dict.get('patient_id'),
                    'medication_name': medication.medication_name,
                    'dosage': medication.dosage,
                    'frequency': medication.frequency,
                    'reminder': reminder_state(medication.next_dose_time is not None)
                }
        
        elif intent == "schedule_appointment":
            # Parse the time string into datetime
            time_str = data_dict.get('time', '')
            appointment_dt = dateparser.parse(time_str)
            
            if not appointment_dt:
                appointment_dt = datetime.utcnow() + timedelta(days=1)
            
            data_dict['appointment_datetime'] = appointment_dt
            appointment = PatientService.schedule_appointment(db, data_dict)
            
            if appointment:
                success = True
                response_data = {
                    'patient_id': data_dict.get('patient_id'),
                    'appointment_type': appointment.appointment_type,
                    'appointment_datetime': appointment.appointment_datetime.strftime('%B %d, %Y at %I:%M %p'),
                    'reminder': reminder_state(True)
                }
        
        elif intent == "query_patient":
            patient_record = PatientService.get_patient_full_record(db, data_dict.get('patient_id'))
            if patient_record:
                success = True
                response_data = patient_record
        
        # Generate natural language response
        response_text = AIAgent.generate_response(intent, success, response_data)
        
        
        # Return in multiple formats for compatibility with different systems
        return {
            "response": response_text,      # Standard field
            "text": response_text,          # Alternative field name
            "message": response_text,       # Alternative field name
            "content": response_text,       # Alternative field name
            "intent": intent,
            "success": success,
            "error": parsed.get("error"),   # Why the AI step failed, if it did
            "data": response_data,          # Structured data
            "user_id": user_id,            # Echo back user info
            "timestamp": datetime.utcnow().isoformat()
        }
    
    except Exception as e:
        error_msg = "Sorry, I encountered an error. Please try again."
        logger.exception("Error processing message")
        
        return {
            "response": error_msg,
            "text": error_msg,
            "message": error_msg,
            "content": error_msg,
            "success": False,
            "timestamp": datetime.utcnow().isoformat()
        }

@router.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "Nurse ETR Assistant",
        "timestamp": datetime.utcnow().isoformat()
    }