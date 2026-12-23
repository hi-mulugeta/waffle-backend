from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Query
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models import AuditAction, User, Draw, Product, Delivery
from app.schemas.claim import NotifyWinnerOut, WinOut, ClaimOut, RedrawOut
from app.services import notify as notify_service
from app.services import claim as claim_service
from app.services.audit import log_action
from app.core.config import settings
from app.models import Spot, SpotStatus, Draw
from sqlalchemy import select

router = APIRouter(tags=["claims"])


@router.post(
    "/products/{product_id}/admin/force-winner/{user_id}",
    summary="[DEV] Force a winner and notify",
    description="Development helper: sets the winner to a specific user (must have a paid entry), then sends the notification. Disabled when APP_ENV=production.",
)
async def force_winner(
    product_id: int,
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if settings.APP_ENV == "production":
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Not available in production"
        )

    # Find a paid spot for the user on this product
    spot = (
        await db.execute(
            select(Spot)
            .where(
                Spot.product_id == product_id,
                Spot.user_id == user_id,
                Spot.status == SpotStatus.PAID,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if not spot:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="User has no paid entry in this product — have them enter first",
        )

    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not draw:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Product not drawn yet — run the draw first",
        )

    draw.winner_user_id = user_id
    draw.winning_spot_id = spot.id
    draw.claim_deadline = None
    draw.claimed_at = None
    draw.notified_at = None
    db.add(draw)
    await db.commit()
    await db.refresh(draw)

    # Immediately notify
    from app.services import notify as notify_service

    result = await notify_service.notify_winner(db, product_id)
    return {"forced_winner": user_id, "notify_result": result}


@router.post(
    "/products/{product_id}/notify-winner",
    response_model=NotifyWinnerOut,
    summary="Notify winner (admin)",
    description="Send SMS to the winner via the configured SMS provider. Sets a 7-day claim deadline. Idempotent.",
)
async def notify_winner(
    product_id: int,
    force: bool = Query(False, description="Resend SMS even if already notified"),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        result = await notify_service.notify_winner(db, product_id, force=force)
        # ▲▲▲ "after the service returns" = right here ▲▲▲
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))

    # these run after the service call, before your endpoint returns
    await log_action(
        db,
        admin.id,
        AuditAction.NOTIFY_WINNER,
        "product",
        product_id,
        {"winner_user_id": result["winner_user_id"]},
    )
    await db.commit()

    # your endpoint's return — must be the LAST line
    return NotifyWinnerOut(**result)


@router.post(
    "/products/{product_id}/claim",
    response_model=ClaimOut,
    summary="Claim win (winner)",
    description="Winner marks their prize as claimed. Must be within the claim window.",
)
async def claim_win(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        d = await claim_service.mark_claimed(db, product_id, user.id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(e))
    return ClaimOut(
        product_id=product_id,
        claimed_at=d.claimed_at,
        message="Claimed! We'll contact you about delivery.",
    )


@router.post(
    "/products/{product_id}/redraw",
    response_model=RedrawOut,
    summary="Redraw next winner (admin)",
    description="Pick the next winner if the claim window expired. Excludes previous winners.",
)
async def redraw(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        d = await claim_service.redraw_next(db, product_id, reason="manual_admin")
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except Exception as e:
        # Defensive: surface serialization / DB errors as 409 with a clean message
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Redraw failed: {type(e).__name__}: {e}",
        )
    return RedrawOut(
        product_id=product_id,
        winner_user_id=d.winner_user_id,
        winning_spot_id=d.winning_spot_id,
        algorithm=d.algorithm,
        seed=d.seed,
        redraw_count=d.redraw_count,
        redrawn_at=d.drawn_at,
    )


@router.get(
    "/me/wins",
    response_model=list[WinOut],
    summary="My wins",
    description="All products the authenticated user has won, with claim status.",
)
async def my_wins(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    draws = (
        await db.execute(
            select(Draw, Product.title, Product.status)
            .join(Product, Product.id == Draw.product_id)
            .where(Draw.winner_user_id == user.id)
            .order_by(Draw.drawn_at.desc())
        )
    ).all()

    out = []
    now = datetime.now(timezone.utc)
    for d, title, p_status in draws:
        delivery = (
            await db.execute(
                select(Delivery).where(Delivery.product_id == d.product_id)
            )
        ).scalar_one_or_none()

        if d.claimed_at is not None:
            claim_status = "claimed"
        elif d.claim_deadline and now > d.claim_deadline:
            claim_status = "expired"
        else:
            claim_status = "unclaimed"

        out.append(
            WinOut(
                product_id=d.product_id,
                product_title=title,
                product_status=p_status.value,
                draw_id=d.id,
                winning_spot_id=d.winning_spot_id,
                drawn_at=d.drawn_at,
                claim_deadline=d.claim_deadline,
                claimed_at=d.claimed_at,
                notified_at=d.notified_at,
                claim_status=claim_status,
                delivery_status=delivery.status.value if delivery else None,
            )
        )
    return out
