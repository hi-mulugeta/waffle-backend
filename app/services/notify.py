from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models import Draw, Product, User, DrawRule
from app.schemas import draw
from app.services.sms import get_sms_provider


def _format_amount(value) -> str:
    return f"{float(value):,.2f}"


async def notify_winner(db: AsyncSession, product_id: int, force: bool = False) -> dict:
    """Send SMS to the winner. Sets draw.claim_deadline + notified_at.
    Idempotent — if already notified, returns existing state."""
    product = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()
    if not product:
        raise LookupError("Product not found")

    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not draw:
        raise PermissionError("Product has not been drawn yet")

    if draw.claimed_at is not None and force:
        raise PermissionError("Winner already claimed — no need to resend")

    was_notified = draw.notified_at is not None
    if was_notified and not force:
        return {
            "product_id": product_id,
            "winner_user_id": draw.winner_user_id,
            "notified_at": draw.notified_at.isoformat(),
            "claim_deadline": (
                draw.claim_deadline.isoformat() if draw.claim_deadline else None
            ),
            "already_notified": True,
            "resent": False,
            "sms_sent": False,
        }

    winner = (
        await db.execute(select(User).where(User.id == draw.winner_user_id))
    ).scalar_one_or_none()
    if not winner:
        raise LookupError("Winner user not found")

    now = datetime.now(timezone.utc)
    deadline = draw.claim_deadline or (now + timedelta(days=settings.CLAIM_WINDOW_DAYS))

    # Build SMS — Amharic-friendly but Latin script for SMS deliverability.
    # (SMS gateways often mangle Ethiopic; send Latin transliteration + numbers.)
    prize = product.title
    message = (
        f"Waffle: You won '{prize}'! "
        f"Claim within {settings.CLAIM_WINDOW_DAYS} days by opening the app. "
        f"Product ID {product.id}."
    )

    provider = get_sms_provider()
    sms_result = {"provider": "unknown", "message_id": None}
    try:
        sms_result = await provider.send(winner.phone, message)
    except Exception as e:
        # Don't fail — record the notification attempt, log the error.
        # Winner can still claim via /me/wins even if SMS fails.
        print(f"[NOTIFY] SMS failed for {winner.phone}: {e}")

    draw.notified_at = now
    draw.claim_deadline = deadline
    db.add(draw)
    await db.commit()
    await db.refresh(draw)

    return {
        "product_id": product_id,
        "winner_user_id": draw.winner_user_id,
        "notified_at": draw.notified_at.isoformat(),
        "claim_deadline": draw.claim_deadline.isoformat(),
        "already_notified": False,
        "resent": was_notified and force,
        "sms_sent": sms_result.get("provider") != "unknown",
        "sms_provider": sms_result.get("provider"),
        "sms_message_id": sms_result.get("message_id"),
    }
