import httpx
import os
from dotenv import load_dotenv
import logging

logger = logging.getLogger(__name__)

load_dotenv()

class TelexService:
    
    def __init__(self):
        self.api_url = os.getenv("TELEX_API_URL", "https://api.telex.im")
        self.bot_token = os.getenv("TELEX_BOT_TOKEN")
    
    async def send_message(self, channel_id: str, message: str):
        """Send message to Telex channel"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.api_url}/messages",
                    headers={
                        "Authorization": f"Bearer {self.bot_token}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "channel_id": channel_id,
                        "text": message
                    },
                    timeout=10.0
                )
                response.raise_for_status()
                return response.json()
        except Exception as e:
            logger.error("Error sending Telex message: %s", e)
            return None
    
    async def register_webhook(self, webhook_url: str):
        """Register webhook with Telex"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.api_url}/webhooks",
                    headers={
                        "Authorization": f"Bearer {self.bot_token}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "url": webhook_url,
                        "events": ["message.created"]
                    },
                    timeout=10.0
                )
                response.raise_for_status()
                return response.json()
        except Exception as e:
            logger.error("Error registering webhook: %s", e)
            return None