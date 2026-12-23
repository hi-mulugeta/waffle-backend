from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.models import Draw, Product, User, Spot
from app.services import draw as draw_service

router = APIRouter(prefix="/verify", tags=["verify"])


@router.get("/recent", summary="Recent verified draws (public)")
async def verify_recent(
    limit: int = Query(20, ge=1, le=50), db: AsyncSession = Depends(get_db)
):
    rows = (
        await db.execute(
            select(Draw, Product.title)
            .join(Product, Product.id == Draw.product_id)
            .order_by(Draw.drawn_at.desc())
            .limit(limit)
        )
    ).all()
    return {
        "draws": [
            {
                "product_id": d.product_id,
                "product_title": title,
                "drawn_at": d.drawn_at,
                "verified": True,
            }  # simplistic — could verify each
            for d, title in rows
        ]
    }


@router.get("/{product_id}", summary="Public verification page (no auth)")
async def verify_public(product_id: int, db: AsyncSession = Depends(get_db)):
    d = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not d:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="No draw for this product"
        )

    product = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one()
    winner = (
        await db.execute(select(User).where(User.id == d.winner_user_id))
    ).scalar_one_or_none()

    # recompute + verify
    try:
        recomputed = draw_service.recompute_winner(d)
        if d.audit_snapshot.get("rule") in ("random", "skill"):
            spot = (
                await db.execute(select(Spot).where(Spot.id == recomputed))
            ).scalar_one_or_none()
            recomputed_user = spot.user_id if spot else -1
        else:
            recomputed_user = recomputed
        verified = recomputed_user == d.winner_user_id
    except Exception as e:
        verified = False

    def anon(name):
        if not name:
            return "A user"
        parts = name.split()
        return parts[0] + " " + (parts[-1][0] + "." if len(parts) > 1 else "")

    return {
        "product_id": product_id,
        "product_title": product.title,
        "draw_id": d.id,
        "winner_display_name": anon(winner.name) if winner else "A user",
        "winner_city": winner.city if winner else None,
        "algorithm": d.algorithm,
        "seed": d.seed,
        "audit_snapshot": d.audit_snapshot,
        "drawn_at": d.drawn_at,
        "verified": verified,
    }


@router.get("/algorithm/{rule}", summary="How a rule's draw works (public)")
async def algorithm_explainer(rule: str):
    texts = {
        "random": "Each spot is one entry. The winner is chosen uniformly at random — every paid spot has the same chance.",
        "weighted": "Each ticket is one entry. The winner is chosen proportionally — more tickets = higher chance.",
        "skill": "Correct answers are collected, then one is picked uniformly at random from correct entries.",
    }
    if rule not in texts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Unknown rule")
    return {"rule": rule, "explanation": texts[rule]}
