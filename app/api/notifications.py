from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import User
from app.services import notifications as notif_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    summary="List my notifications",
    description="List notifications for the authenticated user, newest first.",
)
async def list_notifications(
    unread_only: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await notif_service.list_notifications(
        db, user.id, unread_only, limit, offset
    )


@router.get("/unread-count", summary="Unread notification count")
async def unread_count(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    return {"unread": await notif_service.unread_count(db, user.id)}


@router.post("/{notification_id}/read", summary="Mark one notification as read")
async def mark_read(
    notification_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ok = await notif_service.mark_read(db, user.id, notification_id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return {"status": "read"}


@router.post("/read-all", summary="Mark all notifications as read")
async def mark_all_read(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    count = await notif_service.mark_all_read(db, user.id)
    return {"marked_read": count}


@router.post("/{notification_id}/delete", summary="Delete a notification")
async def delete_notification(
    notification_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ok = await notif_service.delete_notification(db, user.id, notification_id)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return {"status": "deleted"}
