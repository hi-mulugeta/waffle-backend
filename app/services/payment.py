from datetime import datetime, timezone
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Payment, PaymentStatus, Spot, SpotStatus


async def confirm_payment(db: AsyncSession, payment_id: int) -> dict:
    """Idempotently mark a payment as successful and confirm its spots."""
    payment = (
        await db.execute(select(Payment).where(Payment.id == payment_id))
    ).scalar_one_or_none()
    if not payment:
        raise LookupError("Payment not found")

    if payment.status == PaymentStatus.SUCCESS:
        return {
            "payment_id": payment.id,
            "status": "success",
            "spots_confirmed": 0,
            "already_confirmed": True,
        }

    if payment.status in (PaymentStatus.FAILED, PaymentStatus.REFUNDED):
        raise PermissionError(
            f"Payment is {payment.status.value} and cannot be confirmed"
        )

    now = datetime.now(timezone.utc)
    payment.status = PaymentStatus.SUCCESS
    payment.confirmed_at = now
    db.add(payment)

    result = await db.execute(
        update(Spot)
        .where(Spot.payment_id == payment.id, Spot.status == SpotStatus.RESERVED)
        .values(status=SpotStatus.PAID, purchased_at=now, reservation_expires_at=None)
    )
    spots_confirmed = result.rowcount or 0

    await db.commit()
    return {
        "payment_id": payment.id,
        "status": "success",
        "spots_confirmed": spots_confirmed,
        "already_confirmed": False,
    }


async def fail_payment(
    db: AsyncSession, payment_id: int, reason: str | None = None
) -> dict:
    """Mark a payment as failed and release its reserved spots."""
    payment = (
        await db.execute(select(Payment).where(Payment.id == payment_id))
    ).scalar_one_or_none()
    if not payment:
        raise LookupError("Payment not found")
    if payment.status == PaymentStatus.SUCCESS:
        raise PermissionError("Cannot fail an already-successful payment")

    payment.status = PaymentStatus.FAILED
    db.add(payment)
    await db.execute(
        update(Spot)
        .where(Spot.payment_id == payment.id, Spot.status == SpotStatus.RESERVED)
        .values(status=SpotStatus.REFUNDED, reservation_expires_at=None)
    )
    await db.commit()
    return {"payment_id": payment.id, "status": "failed", "reason": reason}
