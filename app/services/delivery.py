from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Delivery, DeliveryStatus, Product, ProductStatus, Draw


async def upsert_delivery(db: AsyncSession, product_id: int, data: dict) -> Delivery:
    """Create or update a delivery for the winner of a drawn product."""
    product = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()
    if not product:
        raise LookupError("Product not found")

    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not draw:
        raise PermissionError(
            "Product has not been drawn yet — no winner to deliver to"
        )

    d = (
        await db.execute(select(Delivery).where(Delivery.product_id == product_id))
    ).scalar_one_or_none()

    if d is None:
        d = Delivery(
            product_id=product_id,
            winner_user_id=draw.winner_user_id,
            status=data.get("status", DeliveryStatus.PENDING),
        )
        db.add(d)

    # update mutable fields
    for field in ("status", "city", "address", "phone", "notes"):
        if field in data and data[field] is not None:
            setattr(d, field, data[field])

    if d.status == DeliveryStatus.DELIVERED and d.delivered_at is None:
        d.delivered_at = datetime.now(timezone.utc)
        product.status = ProductStatus.DELIVERED
        db.add(product)

    await db.commit()
    await db.refresh(d)
    # after commit
    from app.services.notifications import create_notification
    from app.models import NotificationType

    if d.status == DeliveryStatus.SCHEDULED:
        await create_notification(
            db,
            d.winner_user_id,
            NotificationType.DELIVERY_SCHEDULED,
            "Delivery scheduled",
            "Your prize delivery has been scheduled. We'll contact you soon.",
            ref_type="delivery",
            ref_id=d.id,
        )
    elif d.status == DeliveryStatus.DELIVERED:
        await create_notification(
            db,
            d.winner_user_id,
            NotificationType.DELIVERY_DELIVERED,
            "Prize delivered",
            "Your prize has been delivered. Enjoy!",
            ref_type="delivery",
            ref_id=d.id,
        )
    await db.commit()
    return d


async def get_delivery(db: AsyncSession, product_id: int) -> Delivery | None:
    return (
        await db.execute(select(Delivery).where(Delivery.product_id == product_id))
    ).scalar_one_or_none()
