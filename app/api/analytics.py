from datetime import datetime, timezone, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import require_admin
from app.models import (
    User,
    Product,
    ProductStatus,
    Spot,
    SpotStatus,
    Payment,
    PaymentStatus,
    Draw,
    DrawRule,
    Refund,
)
from sqlalchemy import text, literal_column

router = APIRouter(prefix="/admin/analytics", tags=["admin-analytics"])


def _parse_range(date_from: datetime | None, date_to: datetime | None):
    """Default: last 30 days. If only one bound is given, the other is now / 30d ago."""
    now = datetime.now(timezone.utc)
    if date_to is None:
        date_to = now
    if date_from is None:
        date_from = date_to - timedelta(days=30)
    return date_from, date_to


@router.get("/products", summary="Per-product performance (admin)")
async def analytics_products(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    date_from, date_to = _parse_range(date_from, date_to)

    # Per product: paid entries, revenue, unique users, sell-through
    rows = (
        await db.execute(
            select(
                Product.id,
                Product.title,
                Product.category,
                Product.draw_rule,
                Product.status,
                Product.retail_value,
                func.count(Spot.id).label("entries"),
                func.count(func.distinct(Spot.user_id)).label("unique_users"),
                func.coalesce(func.sum(Payment.amount), 0).label("revenue"),
            )
            .join(Spot, Spot.product_id == Product.id, isouter=True)
            .join(Payment, Payment.id == Spot.payment_id, isouter=True)
            .where(
                Product.created_at >= date_from,
                Product.created_at <= date_to,
                Spot.status == SpotStatus.PAID,
                Payment.status == PaymentStatus.SUCCESS,
            )
            .group_by(
                Product.id,
                Product.title,
                Product.category,
                Product.draw_rule,
                Product.status,
                Product.retail_value,
            )
            .order_by(func.coalesce(func.sum(Payment.amount), 0).desc())
            .limit(limit)
        )
    ).all()

    items = []
    for (
        pid,
        title,
        category,
        rule,
        p_status,
        retail_value,
        entries,
        unique_users,
        revenue,
    ) in rows:
        # Compute sell-through for random/weighted from game_config
        product = (
            await db.execute(select(Product).where(Product.id == pid))
        ).scalar_one()
        sell_through_pct = None
        if rule in (DrawRule.RANDOM, DrawRule.WEIGHTED):
            cfg = product.game_config or {}
            total = (
                cfg.get("total_spots")
                if rule == DrawRule.RANDOM
                else cfg.get("total_tickets")
            )
            if total:
                sell_through_pct = round((entries / total) * 100, 1)

        items.append(
            {
                "product_id": pid,
                "title": title,
                "category": category,
                "draw_rule": rule.value,
                "status": p_status.value,
                "retail_value": str(retail_value),
                "entries": entries,
                "unique_users": unique_users,
                "revenue_etb": str(revenue),
                "sell_through_pct": sell_through_pct,
            }
        )

    return {
        "items": items,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
    }


@router.get("/rules", summary="Per-rule totals (admin)")
async def analytics_rules(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    date_from, date_to = _parse_range(date_from, date_to)

    rows = (
        await db.execute(
            select(
                Product.draw_rule,
                func.count(func.distinct(Product.id)).label("product_count"),
                func.count(Spot.id).label("entries"),
                func.coalesce(func.sum(Payment.amount), 0).label("revenue"),
            )
            .join(Spot, Spot.product_id == Product.id, isouter=True)
            .join(Payment, Payment.id == Spot.payment_id, isouter=True)
            .where(
                Product.created_at >= date_from,
                Product.created_at <= date_to,
                Spot.status == SpotStatus.PAID,
                Payment.status == PaymentStatus.SUCCESS,
            )
            .group_by(Product.draw_rule)
        )
    ).all()

    items = []
    for rule, product_count, entries, revenue in rows:
        avg_per_product = float(revenue) / product_count if product_count else 0
        items.append(
            {
                "draw_rule": rule.value,
                "product_count": product_count,
                "entries": entries,
                "revenue_etb": str(revenue),
                "avg_revenue_per_product_etb": str(round(avg_per_product, 2)),
            }
        )

    return {
        "items": items,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
    }


@router.get("/cities", summary="Entries and wins by city (admin)")
async def analytics_cities(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    date_from, date_to = _parse_range(date_from, date_to)

    # Entries by city

    unknown = literal_column("'Unknown'")
    entry_rows = (
        await db.execute(
            select(
                func.coalesce(User.city, unknown).label("city"),
                func.count(Spot.id).label("entries"),
                func.count(func.distinct(Spot.user_id)).label("unique_users"),
                func.coalesce(func.sum(Payment.amount), 0).label("revenue"),
            )
            .select_from(Spot)
            .join(User, User.id == Spot.user_id)
            .join(Payment, Payment.id == Spot.payment_id, isouter=True)
            .where(
                Spot.status == SpotStatus.PAID,
                Payment.status == PaymentStatus.SUCCESS,
                Spot.purchased_at >= date_from,
                Spot.purchased_at <= date_to,
            )
            .group_by(func.coalesce(User.city, unknown))
            .order_by(func.count(Spot.id).desc())
        )
    ).all()

    # Wins by city

    win_rows = (
        await db.execute(
            select(
                func.coalesce(User.city, unknown).label("city"),
                func.count(Draw.id).label("wins"),
            )
            .select_from(Draw)
            .join(User, User.id == Draw.winner_user_id)
            .where(Draw.drawn_at >= date_from, Draw.drawn_at <= date_to)
            .group_by(func.coalesce(User.city, unknown))
        )
    ).all()
    wins_by_city = {c: w for c, w in win_rows}
    wins_by_city = {c: w for c, w in win_rows}

    items = []
    for city, entries, unique_users, revenue in entry_rows:
        items.append(
            {
                "city": city,
                "entries": entries,
                "unique_users": unique_users,
                "revenue_etb": str(revenue),
                "wins": wins_by_city.get(city, 0),
            }
        )

    return {
        "items": items,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
    }


@router.get("/revenue", summary="Daily revenue series (admin)")
async def analytics_revenue(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    date_from, date_to = _parse_range(date_from, date_to)

    # Daily gross revenue
    rows = (
        await db.execute(
            select(
                func.date(Payment.confirmed_at).label("day"),
                func.coalesce(func.sum(Payment.amount), 0).label("gross"),
                func.count(Payment.id).label("count"),
            )
            .where(
                Payment.status == PaymentStatus.SUCCESS,
                Payment.confirmed_at >= date_from,
                Payment.confirmed_at <= date_to,
            )
            .group_by(func.date(Payment.confirmed_at))
            .order_by(func.date(Payment.confirmed_at))
        )
    ).all()

    # Daily refunds
    refund_rows = (
        await db.execute(
            select(
                func.date(Refund.created_at).label("day"),
                func.coalesce(func.sum(Refund.amount), 0).label("refunds"),
            )
            .where(Refund.created_at >= date_from, Refund.created_at <= date_to)
            .group_by(func.date(Refund.created_at))
        )
    ).all()
    refunds_by_day = {str(d): r for d, r in refund_rows}

    items = []
    total_gross = Decimal("0")
    total_refunds = Decimal("0")
    for day, gross, count in rows:
        day_str = str(day)
        refund = Decimal(str(refunds_by_day.get(day_str, 0)))
        net = Decimal(str(gross)) - refund
        total_gross += Decimal(str(gross))
        total_refunds += refund
        items.append(
            {
                "date": day_str,
                "gross_revenue_etb": str(gross),
                "refunds_etb": str(refund),
                "net_revenue_etb": str(net),
                "payment_count": count,
            }
        )

    return {
        "items": items,
        "total_gross_etb": str(total_gross),
        "total_refunds_etb": str(total_refunds),
        "total_net_etb": str(total_gross - total_refunds),
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
    }
