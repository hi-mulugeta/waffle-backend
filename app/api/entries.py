from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import User, ProductStatus, DrawRule
from app.schemas.entry import (
    RandomEntryIn,
    WeightedEntryIn,
    SkillEntryIn,
    EntryCreateOut,
    MyEntriesOut,
)
from app.services import product as product_service
from app.services import entry as entry_service

router = APIRouter(prefix="/products", tags=["entries"])


@router.post(
    "/{product_id}/entries",
    response_model=EntryCreateOut,
    status_code=201,
    summary="Create entry (rule-dispatched)",
    description="Unified entry creation. Payload shape depends on the product's draw_rule: random → spot_numbers, weighted → ticket_count, skill → answer.",
)
async def create_entry(
    product_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await entry_service.release_expired_reservations(db, product_id)

    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    if p.status != ProductStatus.ACTIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Product is not active (status: {p.status.value})",
        )

    try:
        await entry_service._check_city_eligibility(p, user.city)
    except PermissionError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(e))

    # NEW: read payment_method once, validate
    payment_method = body.get("payment_method", "chapa")
    if payment_method not in ("chapa", "wallet"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="payment_method must be 'chapa' or 'wallet'",
        )

    rule_value = (
        p.draw_rule.value if hasattr(p.draw_rule, "value") else str(p.draw_rule).lower()
    )

    try:
        if rule_value == "random":
            parsed = RandomEntryIn(**body)
            return await entry_service.create_random_entries(
                db, p, user, parsed.spot_numbers, payment_method=payment_method
            )
        elif rule_value == "weighted":
            parsed = WeightedEntryIn(**body)
            return await entry_service.create_weighted_entries(
                db, p, user, parsed.ticket_count, payment_method=payment_method
            )
        elif rule_value == "skill":
            parsed = SkillEntryIn(**body)
            return await entry_service.create_skill_entry(
                db, p, user, parsed.answer, payment_method=payment_method
            )
        else:
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Unknown draw_rule: {rule_value}",
            )
    except ValueError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    except PermissionError as e:
        # IMPORTANT: distinguish wallet issues from rate limits!
        msg = str(e)
        if "insufficient" in msg.lower() or "frozen" in msg.lower():
            raise HTTPException(status.HTTP_409_CONFLICT, detail=msg)
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=msg)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.get(
    "/{product_id}/entries/my",
    response_model=MyEntriesOut,
    summary="My entries",
    description="List the authenticated user's entries for a product with totals.",
)
async def my_entries(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    await entry_service.release_expired_reservations(db, product_id)
    return await entry_service.get_my_entries(db, product_id, user.id)
