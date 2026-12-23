from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models import AuditAction, User
from app.schemas.delivery import DeliveryCreateIn, DeliveryOut
from app.services import delivery as delivery_service
from app.services.audit import log_action

router = APIRouter(prefix="/products", tags=["delivery"])


def _out(d) -> DeliveryOut:
    return DeliveryOut(
        delivery_id=d.id,
        product_id=d.product_id,
        winner_user_id=d.winner_user_id,
        status=d.status.value,
        city=d.city,
        address=d.address,
        phone=d.phone,
        notes=d.notes,
        delivered_at=d.delivered_at,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


@router.post(
    "/{product_id}/delivery",
    response_model=DeliveryOut,
    summary="Create or update delivery (admin)",
    description="Mark the winner's prize as scheduled, delivered, or failed. Creates the delivery record on first call. Transitions product to 'delivered' when status becomes 'delivered'.",
)
async def upsert_delivery(
    product_id: int,
    body: DeliveryCreateIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        d = await delivery_service.upsert_delivery(db, product_id, body.model_dump())
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    await log_action(
        db,
        admin.id,
        AuditAction.DELIVERY_UPSERT,
        "delivery",
        d.id,
        {"status": d.status.value},
    )
    await db.commit()
    return _out(d)


@router.get(
    "/{product_id}/delivery",
    response_model=DeliveryOut,
    summary="Get delivery status (admin or winner)",
    description="View delivery status. Only the admin or the winner can access this.",
)
async def get_delivery(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    d = await delivery_service.get_delivery(db, product_id)
    if not d:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="No delivery record for this product"
        )
    is_admin = user.role.value == "admin"
    if not is_admin and d.winner_user_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only the admin or winner can view delivery",
        )
    return _out(d)
