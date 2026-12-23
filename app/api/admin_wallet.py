from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import require_admin
from datetime import datetime, timezone
from app.models import (
    User,
    Wallet,
    WalletStatus,
    WalletTransaction,
    WalletTransactionType,
    Refund,
    Product,
)
from app.services.notifications import create_notification
from app.models import NotificationType
from app.services import wallet as wallet_service
from app.services.audit import log_action
from app.models import AuditAction

router = APIRouter(prefix="/admin", tags=["admin-wallet"])


class FreezeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class AdjustIn(BaseModel):
    amount: Decimal = Field(gt=0, le=100_000)
    reason: str = Field(min_length=1, max_length=500)


@router.get("/wallets", summary="List all wallets (admin)")
async def list_wallets(
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    q = select(Wallet, User.phone, User.name).join(User, User.id == Wallet.user_id)
    if status_filter:
        q = q.where(Wallet.status == WalletStatus(status_filter))
    total = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()
    q = (
        q.order_by(Wallet.balance.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(q)).all()
    return {
        "items": [
            {
                "user_id": w.user_id,
                "phone": phone,
                "name": name,
                "balance": Decimal(str(w.balance)),
                "status": w.status.value,
                "frozen_reason": w.frozen_reason,
                "frozen_at": w.frozen_at,
            }
            for w, phone, name in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/wallets/{user_id}", summary="Get one wallet + ledger (admin)")
async def get_wallet_detail(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    w = (
        await db.execute(select(Wallet).where(Wallet.user_id == user_id))
    ).scalar_one_or_none()
    if not w:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Wallet not found")
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    txs = (
        (
            await db.execute(
                select(WalletTransaction)
                .where(WalletTransaction.user_id == user_id)
                .order_by(WalletTransaction.created_at.desc())
                .limit(100)
            )
        )
        .scalars()
        .all()
    )
    return {
        "user_id": user_id,
        "phone": user.phone if user else None,
        "name": user.name if user else None,
        "balance": Decimal(str(w.balance)),
        "status": w.status.value,
        "frozen_reason": w.frozen_reason,
        "frozen_at": w.frozen_at,
        "transactions": [
            {
                "id": t.id,
                "amount": Decimal(str(t.amount)),
                "balance_after": Decimal(str(t.balance_after)),
                "type": t.type.value,
                "ref_type": t.ref_type,
                "ref_id": t.ref_id,
                "reason": t.reason,
                "created_by": t.created_by,
                "created_at": t.created_at,
            }
            for t in txs
        ],
    }


@router.post("/wallets/{user_id}/freeze", summary="Freeze a wallet (admin)")
async def freeze_wallet(
    user_id: int,
    body: FreezeIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    w = await wallet_service.get_locked_wallet(db, user_id)
    w.status = WalletStatus.FROZEN
    w.frozen_reason = body.reason
    w.frozen_at = datetime.now(timezone.utc) if False else None  # set below
    from datetime import datetime, timezone

    w.frozen_at = datetime.now(timezone.utc)
    db.add(w)
    await db.commit()
    # freeze

    await create_notification(
        db,
        user_id,
        NotificationType.WALLET_FROZEN,
        "Wallet frozen",
        f"Your wallet has been frozen: {body.reason}. Contact support if you have questions.",
        ref_type="wallet",
        ref_id=user_id,
    )
    await db.commit()

    await log_action(
        db,
        admin.id,
        AuditAction.FREEZE_WALLET,
        "wallet",
        user_id,
        {"reason": body.reason},
    )
    await db.commit()

    return {"user_id": user_id, "status": "frozen", "frozen_at": w.frozen_at}


@router.post("/wallets/{user_id}/unfreeze", summary="Unfreeze a wallet (admin)")
async def unfreeze_wallet(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    w = await wallet_service.get_locked_wallet(db, user_id)
    w.status = WalletStatus.ACTIVE
    w.frozen_reason = None
    w.frozen_at = None
    db.add(w)
    await db.commit()
    # unfreeze
    await create_notification(
        db,
        user_id,
        NotificationType.WALLET_UNFROZEN,
        "Wallet unfrozen",
        "Your wallet has been unfrozen. You can now use your balance again.",
        ref_type="wallet",
        ref_id=user_id,
    )
    await db.commit()
    await log_action(db, admin.id, AuditAction.UNFREEZE_WALLET, "wallet", user_id, {})
    await db.commit()
    return {"user_id": user_id, "status": "active"}


@router.post("/wallets/{user_id}/credit", summary="Credit a wallet (admin)")
async def credit_wallet(
    user_id: int,
    body: AdjustIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    tx = await wallet_service.credit_wallet(
        db,
        user_id,
        body.amount,
        tx_type=WalletTransactionType.MANUAL_CREDIT,
        ref_type="admin",
        ref_id=admin.id,
        reason=body.reason,
        created_by=admin.id,
    )
    await db.commit()
    await log_action(
        db,
        admin.id,
        AuditAction.CREDIT_WALLET,
        "wallet",
        user_id,
        {
            "amount": str(body.amount),
            "reason": body.reason,
            "transaction_id": tx.id,
            "new_balance": str(tx.balance_after),
        },
    )
    await db.commit()
    await db.refresh(tx)
    return {"transaction_id": tx.id, "new_balance": Decimal(str(tx.balance_after))}


@router.post("/wallets/{user_id}/debit", summary="Debit a wallet (admin)")
async def debit_wallet(
    user_id: int,
    body: AdjustIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    try:
        tx = await wallet_service.debit_wallet(
            db,
            user_id,
            body.amount,
            tx_type=WalletTransactionType.MANUAL_DEBIT,
            ref_type="admin",
            ref_id=admin.id,
            reason=body.reason,
            created_by=admin.id,
        )
    except ValueError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    await db.commit()
    await db.refresh(tx)
    return {"transaction_id": tx.id, "new_balance": Decimal(str(tx.balance_after))}


@router.get("/refunds", summary="List all refunds (admin)")
async def list_refunds(
    product_id: int | None = None,
    user_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    q = select(Refund)
    if product_id:
        q = q.where(Refund.product_id == product_id)
    if user_id:
        q = q.where(Refund.user_id == user_id)
    total = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()
    q = (
        q.order_by(Refund.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(q)).scalars().all()
    return {
        "items": [
            {
                "refund_id": r.id,
                "payment_id": r.payment_id,
                "user_id": r.user_id,
                "product_id": r.product_id,
                "amount": Decimal(str(r.amount)),
                "reason": r.reason,
                "refunded_by": r.refunded_by,
                "created_at": r.created_at,
            }
            for r in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/wallet-liability", summary="Total wallet liability (admin)")
async def wallet_liability(
    db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)
):
    total_balance = (
        await db.execute(select(func.coalesce(func.sum(Wallet.balance), 0)))
    ).scalar_one()
    user_count = (
        await db.execute(
            select(func.count()).select_from(Wallet).where(Wallet.balance > 0)
        )
    ).scalar_one()
    return {
        "total_balance": Decimal(str(total_balance)),
        "user_count_with_balance": user_count,
    }
