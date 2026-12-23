from fastapi import APIRouter, Request, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.config import settings
from app.models import Notification, NotificationType, User
from app.services import notifications as notif_service

router = APIRouter(prefix="/sms", tags=["sms"])


@router.post("/afromessage/callback", summary="AfroMessage delivery status callback")
async def afromessage_callback(request: Request, db: AsyncSession = Depends(get_db)):
    """AfroMessage POSTs delivery status here. Update audit log + optionally notify admin."""
    body = await request.json()
    # AfroMessage callback payload typically includes:
    # { "message_id": "...", "status": "delivered" | "failed", "to": "2519...", ... }
    message_id = body.get("message_id")
    delivery_status = (body.get("status") or "").lower()

    # For now, log it. If you want, store it against the notification audit entry.
    print(
        f"[AFROMESSAGE CALLBACK] message_id={message_id} status={delivery_status} to={body.get('to')}"
    )

    # Find the notification with this message_id in the audit payload? Not stored today.
    # Option: store the sms_message_id on Draw.notified_at? Or a separate table.
    # For v1: just log. Add persistence later if needed.

    return {"received": True}
