import asyncio
from datetime import datetime, timezone
from sqlalchemy import update, select
from app.core.database import async_session
from app.models import Product, ProductStatus
from app.services.entry import release_expired_reservations
from app.services.claim import auto_redraw_expired
from app.services.refund import auto_refund_stale_closed


async def run_periodic(interval_seconds: int = 60):
    while True:
        try:
            closed = await auto_close_products()
            expired = await auto_expire_reservations()
            redrawn = 0
            async with async_session() as db:
                redrawn = await auto_redraw_expired(db)
            refunded = 0
            async with async_session() as db:
                refunded = await auto_refund_stale_closed(db, grace_hours=24)
            if closed or expired or redrawn or refunded:
                print(
                    f"[SCHEDULER] closed={closed} expired={expired} redrawn={redrawn} refunded={refunded}"
                )
        except Exception as e:
            print(f"[SCHEDULER] error: {e}")
        await asyncio.sleep(interval_seconds)


async def auto_close_products() -> int:
    """Move active products past end_at to closed."""
    async with async_session() as db:
        result = await db.execute(
            update(Product)
            .where(
                Product.status == ProductStatus.ACTIVE,
                Product.end_at < datetime.now(timezone.utc),
            )
            .values(status=ProductStatus.CLOSED)
        )
        await db.commit()
        return result.rowcount or 0


async def auto_expire_reservations() -> int:
    """Release all expired reservations across all products."""
    async with async_session() as db:
        count = await release_expired_reservations(db, product_id=None)
        return count


async def run_periodic(interval_seconds: int = 60):
    """Loop forever: run both cleanup jobs every interval."""
    while True:
        try:
            closed = await auto_close_products()
            expired = await auto_expire_reservations()
            if closed or expired:
                print(f"[SCHEDULER] closed={closed} expired={expired}")
        except Exception as e:
            print(f"[SCHEDULER] error: {e}")
        await asyncio.sleep(interval_seconds)


async def run_periodic(interval_seconds: int = 60):
    while True:
        try:
            closed = await auto_close_products()
            expired = await auto_expire_reservations()
            redrawn = 0
            async with async_session() as db:
                redrawn = await auto_redraw_expired(db)
            if closed or expired or redrawn:
                print(
                    f"[SCHEDULER] closed={closed} expired={expired} redrawn={redrawn}"
                )
        except Exception as e:
            print(f"[SCHEDULER] error: {e}")
        await asyncio.sleep(interval_seconds)
