from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Draw, Product, Spot, SpotStatus, ProductStatus, User
from app.services.draw_engine import draw_winner


async def mark_claimed(db: AsyncSession, product_id: int, user_id: int) -> Draw:
    """Winner claims their prize. Sets claimed_at. Product moves to delivered-ready."""
    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not draw:
        raise LookupError("No draw for this product")
    if draw.winner_user_id != user_id:
        raise PermissionError("You are not the winner of this product")
    if draw.claimed_at is not None:
        return draw  # idempotent
    if draw.claim_deadline and datetime.now(timezone.utc) > draw.claim_deadline:
        raise PermissionError("Claim window has expired")

    draw.claimed_at = datetime.now(timezone.utc)
    db.add(draw)
    await db.commit()
    await db.refresh(draw)
    # after commit and refresh
    from app.services.notifications import create_notification
    from app.models import NotificationType

    await create_notification(
        db,
        user_id,
        NotificationType.WINNER_CLAIMED,
        "Claim confirmed",
        "You claimed your prize. We'll contact you about delivery soon.",
        ref_type="draw",
        ref_id=draw.id,
    )
    await db.commit()

    return draw


async def redraw_next(
    db: AsyncSession, product_id: int, reason: str = "claim_expired"
) -> Draw:
    """Pick the next winner from remaining paid spots (excluding previous winners).
    Increments redraw_count. Resets claim_deadline."""
    product = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()
    if not product:
        raise LookupError("Product not found")

    draw = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if not draw:
        raise PermissionError("No initial draw to redraw from")

    # Previous winners are recorded in audit_snapshot history; for simplicity,
    # exclude the current winner's user_id and any user_id in redraw_history.
    history = draw.audit_snapshot.get("redraw_history", [])
    excluded_users = {draw.winner_user_id} | {h["winner_user_id"] for h in history}

    paid_spots = (
        (
            await db.execute(
                select(Spot).where(
                    Spot.product_id == product_id, Spot.status == SpotStatus.PAID
                )
            )
        )
        .scalars()
        .all()
    )

    eligible = [s for s in paid_spots if s.user_id not in excluded_users]
    if not eligible:
        raise ValueError(
            "No eligible spots left for redraw — all paid participants have won"
        )

    result = draw_winner(product, eligible)

    # Append history before overwriting
    import copy

    current_snapshot_no_history = {
        k: v for k, v in draw.audit_snapshot.items() if k != "redraw_history"
    }

    history.append(
        {
            "winner_user_id": draw.winner_user_id,
            "winning_spot_id": draw.winning_spot_id,
            "seed": draw.seed,
            "algorithm": draw.algorithm,
            "audit_snapshot": copy.deepcopy(
                draw.audit_snapshot
            ),  # ← deep copy, no aliasing
            "drawn_at": draw.drawn_at.isoformat(),
            "redrawn_at": datetime.now(timezone.utc).isoformat(),
            "reason": reason,
        }
    )

    draw.winner_user_id = result.winner_user_id
    draw.winning_spot_id = result.winning_spot_id
    draw.algorithm = result.algorithm
    draw.seed = result.seed
    draw.audit_snapshot = {**result.audit_snapshot, "redraw_history": history}
    draw.drawn_at = datetime.now(timezone.utc)
    draw.redraw_count = (draw.redraw_count or 0) + 1
    draw.claim_deadline = None
    draw.claimed_at = None
    draw.notified_at = None
    db.add(draw)
    await db.commit()
    await db.refresh(draw)
    return draw


async def auto_redraw_expired(db: AsyncSession) -> int:
    """Scheduler helper: redraw any product whose claim_deadline passed unclaimed."""
    now = datetime.now(timezone.utc)
    expired = (
        (
            await db.execute(
                select(Draw).where(
                    Draw.claim_deadline.is_not(None),
                    Draw.claim_deadline < now,
                    Draw.claimed_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )

    count = 0
    for d in expired:
        try:
            await redraw_next(db, d.product_id, reason="claim_expired")
            count += 1
        except Exception as e:
            print(f"[AUTO-REDRAW] product {d.product_id} failed: {e}")
    return count
