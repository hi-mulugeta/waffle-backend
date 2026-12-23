from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.models import Product, Draw, User, Spot, SpotStatus, Payment, PaymentStatus

router = APIRouter(tags=["stats"])


@router.get(
    "/products/{product_id}/activity", summary="Recent activity on a product (public)"
)
async def product_activity(
    product_id: int,
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Spot, User.name, User.city)
            .join(User, User.id == Spot.user_id)
            .where(
                Spot.product_id == product_id,
                Spot.status.in_([SpotStatus.PAID, SpotStatus.RESERVED]),
            )
            .order_by(Spot.created_at.desc())
            .limit(limit)
        )
    ).all()

    def anonymize(name):
        if not name:
            return "A user"
        parts = name.split()
        return parts[0] + " " + (parts[-1][0] + "." if len(parts) > 1 else "")

    return {
        "activity": [
            {
                "display_name": anonymize(name),
                "city": city,
                "spot_number": spot.spot_number,
                "entered_at": spot.created_at,
            }
            for spot, name, city in rows
        ]
    }


@router.get("/stats", summary="Platform-wide stats (public)")
async def platform_stats(db: AsyncSession = Depends(get_db)):
    total_draws = (
        await db.execute(select(func.count()).select_from(Draw))
    ).scalar_one()
    total_prizes = (
        await db.execute(
            select(func.coalesce(func.sum(Product.retail_value), 0)).join(
                Draw, Draw.product_id == Product.id
            )
        )
    ).scalar_one()
    total_entries = (
        await db.execute(
            select(func.count()).select_from(Spot).where(Spot.status == SpotStatus.PAID)
        )
    ).scalar_one()
    total_winners = (
        await db.execute(select(func.count()).select_from(Draw))
    ).scalar_one()

    return {
        "total_draws": total_draws,
        "total_prizes_value_etb": str(total_prizes),
        "total_paid_entries": total_entries,
        "total_winners": total_winners,
    }


@router.get("/winners/recent", summary="Recent winners (public, anonymized)")
async def recent_winners(
    limit: int = Query(20, ge=1, le=50), db: AsyncSession = Depends(get_db)
):
    rows = (
        await db.execute(
            select(Draw, Product.title, Product.retail_value, User.name, User.city)
            .join(Product, Product.id == Draw.product_id)
            .join(User, User.id == Draw.winner_user_id)
            .order_by(Draw.drawn_at.desc())
            .limit(limit)
        )
    ).all()

    def anonymize(name):
        if not name:
            return "A user"
        parts = name.split()
        return parts[0] + " " + (parts[-1][0] + "." if len(parts) > 1 else "")

    return {
        "winners": [
            {
                "product_title": title,
                "retail_value": str(rv),
                "display_name": anonymize(name),
                "city": city,
                "drawn_at": d.drawn_at,
            }
            for d, title, rv, name, city in rows
        ]
    }
