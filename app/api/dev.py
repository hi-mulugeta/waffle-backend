# app/api/dev.py (new) — wire into main.py
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from app.core.config import settings
from app.core.deps import require_admin
from app.models import User
from app.services.sms import get_sms_provider

router = APIRouter(prefix="/dev", tags=["dev"])


class SmsTestIn(BaseModel):
    phone: str
    message: str = "This is a Waffle test message."


@router.post("/sms-test", summary="[DEV] Send a test SMS via the configured provider")
async def sms_test(body: SmsTestIn, admin: User = Depends(require_admin)):
    if settings.APP_ENV == "production":
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Not available in production"
        )
    provider = get_sms_provider()
    try:
        result = await provider.send(body.phone, body.message)
    except Exception as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"SMS send failed: {e}")
    return {
        "provider": result.get("provider"),
        "message_id": result.get("message_id"),
        "ok": True,
    }
