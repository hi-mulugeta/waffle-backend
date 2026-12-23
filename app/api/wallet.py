from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.models import User, Refund, Wallet, WalletTransaction, Product
from app.services import wallet as wallet_service
from app.services import refund as refund_service
from sqlalchemy import func
from app.services.audit import log_action
from app.models import AuditAction

router = APIRouter(tags=["wallet"])


@router.get(
    "/wallet",
    summary="My wallet",
    description="Wallet balance and recent transactions. can_withdraw is false in v1.",
)
async def get_wallet(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    return await wallet_service.get_wallet_with_recent_tx(db, user.id)


@router.get("/wallet/transactions", summary="My wallet transactions")
async def my_wallet_tx(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = (
        (
            await db.execute(
                select(WalletTransaction)
                .where(WalletTransaction.user_id == user.id)
                .order_by(WalletTransaction.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    total = (
        await db.execute(
            select(func.count())
            .select_from(WalletTransaction)
            .where(WalletTransaction.user_id == user.id)
        )
    ).scalar_one()
    return {
        "items": [
            {
                "id": t.id,
                "amount": Decimal(str(t.amount)),
                "balance_after": Decimal(str(t.balance_after)),
                "type": t.type.value,
                "ref_type": t.ref_type,
                "ref_id": t.ref_id,
                "reason": t.reason,
                "created_at": t.created_at,
            }
            for t in rows
        ],
        "total": total,
    }


@router.get("/me/refunds", summary="My refund history")
async def my_refunds(
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    rows = (
        (
            await db.execute(
                select(Refund)
                .where(Refund.user_id == user.id)
                .order_by(Refund.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "refund_id": r.id,
            "payment_id": r.payment_id,
            "amount": Decimal(str(r.amount)),
            "reason": r.reason,
            "product_id": r.product_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


# --- Admin refund control ---
@router.post(
    "/products/{product_id}/cancel-with-refund",
    summary="Cancel product and refund all entries (admin)",
    description="Only closed products with no draw can be cancelled. Idempotent — returns 409 if already cancelled.",
)
async def cancel_with_refund(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        result = await refund_service.cancel_product_with_refund(
            db, product_id, refunded_by=admin.id
        )

    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    await log_action(
        db,
        admin.id,
        AuditAction.CANCEL_REFUND,
        "product",
        product_id,
        {
            "refunded_count": result["refunded_count"],
            "total_refunded": str(result["total_refunded"]),
        },
    )
    await db.commit()
    return result
