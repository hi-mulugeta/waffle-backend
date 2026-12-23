from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Product, Spot, SpotStatus, ProductStatus, DrawRule


async def compute_counts(db: AsyncSession, product: Product) -> dict:
    """Return spots_total, spots_taken, spots_remaining for any rule."""
    taken = (
        await db.execute(
            select(func.count())
            .select_from(Spot)
            .where(Spot.product_id == product.id, Spot.status == SpotStatus.PAID)
        )
    ).scalar_one()

    if product.draw_rule == DrawRule.RANDOM:
        total = product.game_config.get("total_spots")
        remaining = max(total - taken, 0) if total is not None else None
    else:
        total = None
        remaining = None

    return {"spots_total": total, "spots_taken": taken, "spots_remaining": remaining}


def time_remaining_seconds(product: Product) -> int:
    now = datetime.now(timezone.utc)
    end = product.end_at
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    return max(int((end - now).total_seconds()), 0)


async def get_product_or_none(db: AsyncSession, product_id: int) -> Product | None:
    return (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()


async def list_products(
    db: AsyncSession,
    *,
    status: str = "active",
    category: str | None = None,
    city: str | None = None,
    rule: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Product], int]:
    q = select(Product)

    if status != "all":
        q = q.where(Product.status == ProductStatus(status))
    if category:
        q = q.where(Product.category == category)
    if rule:
        q = q.where(Product.draw_rule == DrawRule(rule))
    if city:
        q = q.where((Product.city_scope.is_(None)) | (Product.city_scope == city))

    total = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()

    q = (
        q.order_by(Product.start_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = (await db.execute(q)).scalars().all()
    return list(items), total


async def get_user_entries(
    db: AsyncSession, product_id: int, user_id: int
) -> list[dict]:
    rows = (
        (
            await db.execute(
                select(Spot)
                .where(Spot.product_id == product_id, Spot.user_id == user_id)
                .order_by(Spot.id)
            )
        )
        .scalars()
        .all()
    )
    return [
        {"spot_id": s.id, "spot_number": s.spot_number, "status": s.status.value}
        for s in rows
    ]
