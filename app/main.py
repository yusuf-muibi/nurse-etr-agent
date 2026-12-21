from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine, Base, SessionLocal, add_missing_columns
from app.routers import agent
from app.security import check_webhook_secret
from app.services.reminder_service import ReminderService
from contextlib import asynccontextmanager
import logging
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create database tables
Base.metadata.create_all(bind=engine)
add_missing_columns()

# Initialize reminder service
reminder_service = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    global reminder_service
    
    # Startup
    logger.info("Starting Nurse ETR Assistant")
    reminder_service = ReminderService()
    reminder_service.start()
    logger.info("Application started")
    
    yield
    
    # Shutdown
    logger.info("Shutting down")
    if reminder_service and reminder_service.scheduler:
        reminder_service.scheduler.shutdown()

# Create FastAPI app
app = FastAPI(
    title="Nurse ETR Assistant",
    description="AI-powered healthcare assistant for nurses",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(agent.router)

@app.get("/")
async def root():
    """Root endpoint - GET"""
    return {
        "message": "Welcome to Nurse ETR Assistant API",
        "status": "operational",
        "docs": "/docs",
        "endpoints": {
            "message": "/agent/message",
            "health": "/agent/health"
        }
    }

@app.post("/")
async def root_post(request: Request):
    """
    Root endpoint - POST
    Handles Telex messages sent to root URL
    """
    check_webhook_secret(request)
    try:
        body = await request.json()
        data = body.get('data') if isinstance(body.get('data'), dict) else {}

        # Extract message from various possible field names
        message_text = (
            body.get('message') or
            body.get('text') or
            body.get('content') or
            data.get('message', '') or
            data.get('text', '')
        ).strip()

        user_id = (
            body.get('user_id') or
            body.get('userId') or
            body.get('sender_id') or
            body.get('from') or
            'telex_user'
        )

        if not message_text:
            logger.warning("POST / received without a message (fields: %s)", sorted(body.keys()))
            return {
                "error": "No message found",
                "response": "Please provide a message to process."
            }

        logger.info("Processing message from %s", user_id)

        # Import required modules
        from app.routers.agent import MessageRequest, process_message

        message_request = MessageRequest(message=message_text, user_id=str(user_id))

        db = SessionLocal()
        try:
            return await process_message(message_request, db)
        finally:
            db.close()

    except Exception:
        logger.exception("Error in root POST handler")

        error_msg = "Sorry, I encountered an error processing your request."
        return {
            "response": error_msg,
            "text": error_msg,
            "message": error_msg,
            "content": error_msg,
        }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)