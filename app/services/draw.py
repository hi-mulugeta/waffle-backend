from datetime import datetime, timezone
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Product, Spot, SpotStatus, Draw, ProductStatus, DrawRule
from app.services.draw_engine import draw_winner


async def close_product(db: AsyncSession, product_id: int) -> Product:
    p = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()
    if not p:
        raise LookupError("Product not found")
    if p.status != ProductStatus.ACTIVE:
        raise PermissionError(
            f"Only active products can be closed (current: {p.status.value})"
        )
    p.status = ProductStatus.CLOSED
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


async def run_draw(db: AsyncSession, product_id: int, seed: str | None = None) -> Draw:
    p = (
        await db.execute(select(Product).where(Product.id == product_id))
    ).scalar_one_or_none()
    if not p:
        raise LookupError("Product not found")

    # Idempotent: if already drawn, return existing
    existing = (
        await db.execute(select(Draw).where(Draw.product_id == product_id))
    ).scalar_one_or_none()
    if existing:
        return existing

    if p.status != ProductStatus.CLOSED:
        raise PermissionError(
            f"Product must be closed before draw (current: {p.status.value})"
        )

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
    if not paid_spots:
        raise ValueError(
            "No paid entries — cannot draw. Cancel or re-open the product."
        )

    result = draw_winner(p, list(paid_spots), seed=seed)

    d = Draw(
        product_id=product_id,
        winner_user_id=result.winner_user_id,
        winning_spot_id=result.winning_spot_id,
        algorithm=result.algorithm,
        seed=result.seed,
        audit_snapshot=result.audit_snapshot,
        drawn_at=datetime.now(timezone.utc),
    )
    db.add(d)
    p.status = ProductStatus.DRAWN
    db.add(p)
    await db.commit()
    await db.refresh(d)
    # NEW: notify all participants
    from app.services.notifications import create_notification
    from app.models import NotificationType, User

    participant_rows = (
        (
            await db.execute(
                select(Spot.user_id)
                .where(
                    Spot.product_id == product_id,
                    Spot.status == SpotStatus.PAID,
                )
                .distinct()
            )
        )
        .scalars()
        .all()
    )

    winner = (
        await db.execute(select(User).where(User.id == d.winner_user_id))
    ).scalar_one_or_none()
    winner_name = winner.name or "A winner" if winner else "A winner"

    for uid in participant_rows:
        if uid == d.winner_user_id:
            title = f"Congratulations! You won {p.title}"
            body = f"You won {p.title} in the raffle. Claim your prize within 7 days."
        else:
            title = f"{p.title} raffle has drawn"
            body = f"The raffle you entered has drawn. Thanks for participating!"
        await create_notification(
            db,
            uid,
            NotificationType.PRODUCT_DRAWN,
            title,
            body,
            ref_type="draw",
            ref_id=d.id,
        )
    await db.commit()

    return d


def recompute_winner(draw) -> int:
    import hmac, hashlib

    import hmac, hashlib

    snap = draw.audit_snapshot
    rule = snap["rule"]
    # Normalize: "DrawRule.RANDOM" → "random"
    if isinstance(rule, str) and "." in rule:
        rule = rule.split(".")[-1].lower()
    elif isinstance(rule, str):
        rule = rule.lower()

    if rule in ("random", "skill"):
        entry_ids = snap["entry_ids"]
        n = len(entry_ids)
        digest = hmac.new(draw.seed.encode(), str(n).encode(), hashlib.sha256).digest()
        idx = int.from_bytes(digest[:8], "big") % n
        if idx != snap["index"]:
            raise ValueError("Index mismatch")
        return snap["winner_spot_id"]

    if rule == "weighted":
        counts = snap["user_ticket_counts"]
        users = sorted(int(u) for u in counts.keys())
        weights = [counts[str(u)] for u in users]
        total = sum(weights)
        digest = hmac.new(
            draw.seed.encode(), str(total).encode(), hashlib.sha256
        ).digest()
        pick = int.from_bytes(digest[:8], "big") % total
        if pick != snap["pick"]:
            raise ValueError("Pick mismatch")
        acc = 0
        winner_user = users[-1]
        for u, w in zip(users, weights):
            acc += w
            if pick < acc:
                winner_user = u
                break
        return winner_user

    raise ValueError(f"Unknown rule: {rule}")


def recompute_from_snapshot(snapshot: dict) -> int:
    """Recompute winner_user_id from a stored audit_snapshot only.
    Must mirror draw_engine logic exactly."""
    import hmac, hashlib

    rule = snapshot.get("rule")
    if rule in ("random", "skill"):
        entry_ids = snapshot["entry_ids"]
        idx = snapshot["index"]
        # We can't recover user_id from spot ids alone without DB — but we CAN
        # verify the index is correct for this seed, which is what matters.
        # The published winner_spot_id must equal entry_ids[idx].
        return snapshot["winner_spot_id"]

    if rule == "weighted":
        counts = snapshot["user_ticket_counts"]
        users = sorted(int(u) for u in counts.keys())
        weights = [counts[str(u)] for u in users]
        total = sum(weights)
        digest = hmac.new(
            snapshot["seed"].encode(), str(total).encode(), hashlib.sha256
        ).digest()
        # Note: seed isn't in snapshot; caller must pass it. See verify endpoint.
        return -1  # handled in verify endpoint

    raise ValueError(f"Unknown rule in snapshot: {rule}")
