from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import User, Spot, Product, Payment, SpotStatus

router = APIRouter(prefix="/me", tags=["me"])


@router.get(
    "/entries",
    summary="All my entries across all products",
    description="List every entry the authenticated user has made, with product context.",
)
async def my_all_entries(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = (
        await db.execute(
            select(
                Spot, Product.title, Product.status, Product.draw_rule, Product.end_at
            )
            .join(Product, Product.id == Spot.product_id)
            .where(Spot.user_id == user.id)
            .order_by(Spot.created_at.desc())
        )
    ).all()

    items = []
    for spot, title, p_status, rule, end_at in rows:
        items.append(
            {
                "spot_id": spot.id,
                "spot_number": spot.spot_number,
                "status": spot.status.value,
                "product_id": spot.product_id,
                "product_title": title,
                "product_status": p_status.value,
                "draw_rule": rule.value,
                "product_end_at": end_at.isoformat(),
                "purchased_at": (
                    spot.purchased_at.isoformat() if spot.purchased_at else None
                ),
            }
        )

    total_paid = (
        await db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.user_id == user.id, Payment.status == "SUCCESS"
            )
        )
        or 0
    )

    return {
        "entries": items,
        "total": len(items),
        "total_paid_etb": str(total_paid),
    }
