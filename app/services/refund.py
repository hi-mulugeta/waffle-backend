from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    Payment,
    PaymentStatus,
    Refund,
    Product,
    ProductStatus,
    WalletTransactionType,
    Draw,
    User,
)
from app.services import wallet as wallet_service


async def refund_payment(
    db: AsyncSession,
    payment: Payment,
    product_id: int,
    reason: str,
    refunded_by: int | None,
) -> Refund:
    """Refund one payment to the user's wallet. Idempotent — if already refunded, returns existing."""
    existing = (
        await db.execute(select(Refund).where(Refund.payment_id == payment.id))
    ).scalar_one_or_none()
    if existing:
        return existing

    if payment.status != PaymentStatus.SUCCESS:
        raise ValueError(
            f"Payment {payment.id} is not successful (status: {payment.status.value})"
        )

    amount = Decimal(str(payment.amount))

    # Credit wallet
    tx = await wallet_service.credit_wallet(
        db,
        payment.user_id,
        amount,
        tx_type=WalletTransactionType.REFUND,
        ref_type="refund",
        ref_id=None,  # set after refund row is created
        reason=f"Refund for cancelled raffle (product {product_id})",
        created_by=refunded_by,
    )

    refund = Refund(
        payment_id=payment.id,
        user_id=payment.user_id,
        product_id=product_id,
        amount=amount,
        reason=reason,
        refunded_by=refunded_by,
    )
    db.add(refund)
    await db.flush()

    tx.ref_id = refund.id
    db.add(tx)
    await db.flush()
    # after refund is created
    from app.services.notifications import create_notification
    from app.models import NotificationType

    await create_notification(
        db,
        payment.user_id,
        NotificationType.REFUND_RECEIVED,
        f"Refund received: {amount} ብር",
        f"You received a refund of {amount} ETB to your wallet because a raffle was cancelled.",
        ref_type="refund",
        ref_id=refund.id,
    )
    return refund


async def cancel_product_with_refund(
    db: AsyncSession,
    product_id: int,
    refunded_by: int | None,
    reason: str = "product_cancelled",
) -> dict:
    """Cancel a closed, non-drawn product and refund every successful payment."""
    product = (
        await db.execute(
            select(Product).where(Product.id == product_id).with_for_update()
        )
    ).scalar_one_or_none()
    if not product:
        raise LookupError("Product not found")

    if product.status != ProductStatus.CLOSED:
        raise PermissionError(
            f"Only closed products can be cancelled with refund (current: {product.status.value})"
        )

    # Check no draw exists
    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if draw:
        raise PermissionError("Cannot refund a drawn product")

    if product.refunded_at is not None:
        raise PermissionError("Product already refunded")

    # Find all successful payments not yet refunded
    payments = (
        (
            await db.execute(
                select(Payment).where(
                    Payment.product_id == product_id,
                    Payment.status == PaymentStatus.SUCCESS,
                )
            )
        )
        .scalars()
        .all()
    )

    refunds = []
    total = Decimal("0")
    for p in payments:
        try:
            r = await refund_payment(db, p, product_id, reason, refunded_by)
            refunds.append(
                {
                    "payment_id": p.id,
                    "user_id": p.user_id,
                    "amount": Decimal(str(r.amount)),
                }
            )
            total += Decimal(str(r.amount))
        except ValueError as e:
            # Payment failed or already refunded — skip
            print(f"[REFUND] skipped payment {p.id}: {e}")

    product.status = ProductStatus.CANCELLED
    product.refunded_at = datetime.now(timezone.utc)
    product.refund_reason = reason
    db.add(product)
    await db.commit()

    return {
        "product_id": product_id,
        "status": "cancelled",
        "refunded_count": len(refunds),
        "total_refunded": total,
        "refunds": refunds,
    }


async def auto_refund_stale_closed(db: AsyncSession, grace_hours: int = 24) -> int:
    """Scheduler: cancel+refund products closed > grace_hours ago with no draw."""
    from datetime import timedelta

    cutoff = datetime.now(timezone.utc) - timedelta(hours=grace_hours)
    products = (
        (
            await db.execute(
                select(Product).where(
                    Product.status == ProductStatus.CLOSED,
                    Product.end_at < cutoff,
                    Product.refunded_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )

    count = 0
    for p in products:
        # Skip if already drawn (shouldn't happen, but be safe)
        draw = (
            await db.execute(select(Draw).where(Draw.product_id == p.id))
        ).scalar_one_or_none()
        if draw:
            continue
        try:
            await cancel_product_with_refund(
                db, p.id, refunded_by=None, reason="auto_refund_after_grace"
            )
            count += 1
        except Exception as e:
            print(f"[AUTO-REFUND] product {p.id} failed: {e}")
    return count
