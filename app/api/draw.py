from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import require_admin
from app.models import AuditAction, User, Product, Draw, Spot
from app.schemas.draw import DrawOut, DrawVerifyOut
from app.services import draw as draw_service
from app.services.audit import log_action

router = APIRouter(prefix="/products", tags=["draw"])


@router.post(
    "/{product_id}/close",
    response_model=dict,
    summary="Close product (admin)",
    description="Move an active product to closed. No new entries allowed after closing.",
)
async def close_product(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        p = await draw_service.close_product(db, product_id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    await log_action(db, admin.id, AuditAction.PRODUCT_CLOSE, "product", p.id, {})
    await db.commit()
    return {"product_id": p.id, "status": p.status.value}


@router.post(
    "/{product_id}/draw",
    response_model=DrawOut,
    summary="Run draw (admin)",
    description="Run the draw for a closed product. Idempotent — calling twice returns the existing draw.",
)
async def run_draw(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        d = await draw_service.run_draw(db, product_id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    await log_action(
        db,
        admin.id,
        AuditAction.PRODUCT_DRAW,
        "draw",
        d.id,
        {"winner_user_id": d.winner_user_id, "algorithm": d.algorithm},
    )
    await db.commit()
    return DrawOut(
        draw_id=d.id,
        product_id=d.product_id,
        winner_user_id=d.winner_user_id,
        winning_spot_id=d.winning_spot_id,
        algorithm=d.algorithm,
        seed=d.seed,
        audit_snapshot=d.audit_snapshot,
        drawn_at=d.drawn_at,
        claim_deadline=d.claim_deadline,
        claimed_at=d.claimed_at,
        notified_at=d.notified_at,
    )


@router.get(
    "/{product_id}/draw",
    response_model=DrawOut,
    summary="Get draw result (public)",
    description="Public draw result with audit snapshot. Anyone can verify it.",
)
async def get_draw(product_id: int, db: AsyncSession = Depends(get_db)):
    d = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not d:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="No draw yet for this product"
        )
    return DrawOut(
        draw_id=d.id,
        product_id=d.product_id,
        winner_user_id=d.winner_user_id,
        winning_spot_id=d.winning_spot_id,
        algorithm=d.algorithm,
        seed=d.seed,
        audit_snapshot=d.audit_snapshot,
        drawn_at=d.drawn_at,
        claim_deadline=d.claim_deadline,
        claimed_at=d.claimed_at,
        notified_at=d.notified_at,
    )


@router.get(
    "/{product_id}/draw/verify",
    response_model=DrawVerifyOut,
    summary="Verify draw (public)",
    description="Recompute the winner from the published seed and audit snapshot, confirm it matches. This is the trust endpoint.",
)
async def verify_draw(product_id: int, db: AsyncSession = Depends(get_db)):
    d = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not d:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="No draw yet for this product"
        )

    try:
        recomputed = draw_service.recompute_winner(d)
    except Exception as e:
        return DrawVerifyOut(
            verified=False,
            published_winner_user_id=d.winner_user_id,
            recomputed_winner_user_id=-1,
            algorithm=d.algorithm,
            seed=d.seed,
            message=f"Verification error: {e}",
        )

    # Map spot_id → user_id for random/skill
    if d.audit_snapshot["rule"] in ("random", "skill"):
        spot = (
            await db.execute(select(Spot).where(Spot.id == recomputed))
        ).scalar_one_or_none()
        recomputed_user_id = spot.user_id if spot else -1
    else:
        recomputed_user_id = recomputed

    verified = recomputed_user_id == d.winner_user_id
    return DrawVerifyOut(
        verified=verified,
        published_winner_user_id=d.winner_user_id,
        recomputed_winner_user_id=recomputed_user_id,
        algorithm=d.algorithm,
        seed=d.seed,
        message=(
            "Draw verified: winner matches recomputation."
            if verified
            else "MISMATCH — draw may have been tampered with."
        ),
    )
