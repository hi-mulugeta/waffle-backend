from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    Wallet,
    WalletTransaction,
    WalletStatus,
    WalletTransactionType,
    Refund,
    Payment,
    PaymentStatus,
    Spot,
    SpotStatus,
    Product,
    ProductStatus,
    User,
)


async def get_or_create_wallet(db: AsyncSession, user_id: int) -> Wallet:
    w = (
        await db.execute(select(Wallet).where(Wallet.user_id == user_id))
    ).scalar_one_or_none()
    if not w:
        w = Wallet(user_id=user_id, balance=0, currency="ETB")
        db.add(w)
        await db.flush()
    return w


async def _apply_ledger(
    db: AsyncSession,
    wallet: Wallet,
    amount: Decimal,
    tx_type: WalletTransactionType,
    ref_type: str | None,
    ref_id: int | None,
    reason: str | None,
    created_by: int | None = None,
) -> WalletTransaction:
    """Apply a signed amount to the wallet and write the ledger row.
    Caller must hold a FOR UPDATE lock on the wallet (via get_locked_wallet)."""
    new_balance = Decimal(str(wallet.balance)) + amount
    if new_balance < 0:
        raise ValueError("Insufficient balance")
    wallet.balance = new_balance
    db.add(wallet)
    tx = WalletTransaction(
        user_id=wallet.user_id,
        amount=amount,
        balance_after=new_balance,
        type=tx_type,
        ref_type=ref_type,
        ref_id=ref_id,
        reason=reason,
        created_by=created_by,
    )
    db.add(tx)
    await db.flush()
    return tx


async def get_locked_wallet(db: AsyncSession, user_id: int) -> Wallet:
    """Fetch wallet with FOR UPDATE lock to serialize concurrent mutations."""
    w = (
        await db.execute(
            select(Wallet).where(Wallet.user_id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if not w:
        w = Wallet(user_id=user_id, balance=0, currency="ETB")
        db.add(w)
        await db.flush()
        w = (
            await db.execute(
                select(Wallet).where(Wallet.user_id == user_id).with_for_update()
            )
        ).scalar_one()
    return w


async def credit_wallet(
    db: AsyncSession,
    user_id: int,
    amount: Decimal,
    tx_type: WalletTransactionType,
    ref_type: str | None,
    ref_id: int | None,
    reason: str | None,
    created_by: int | None = None,
) -> WalletTransaction:
    """Credit a wallet (idempotency handled by caller)."""
    if amount <= 0:
        raise ValueError("Credit amount must be positive")
    wallet = await get_locked_wallet(db, user_id)
    tx = await _apply_ledger(
        db, wallet, amount, tx_type, ref_type, ref_id, reason, created_by
    )
    return tx


async def debit_wallet(
    db: AsyncSession,
    user_id: int,
    amount: Decimal,
    tx_type: WalletTransactionType,
    ref_type: str | None,
    ref_id: int | None,
    reason: str | None,
    created_by: int | None = None,
) -> WalletTransaction:
    """Debit a wallet. Raises ValueError if insufficient balance or frozen."""
    if amount <= 0:
        raise ValueError("Debit amount must be positive")
    wallet = await get_locked_wallet(db, user_id)
    if wallet.status == WalletStatus.FROZEN:
        raise PermissionError("Wallet is frozen")
    tx = await _apply_ledger(
        db, wallet, -amount, tx_type, ref_type, ref_id, reason, created_by
    )
    return tx


async def get_wallet_with_recent_tx(
    db: AsyncSession, user_id: int, limit: int = 50
) -> dict:
    wallet = await get_or_create_wallet(db, user_id)
    txs = (
        (
            await db.execute(
                select(WalletTransaction)
                .where(WalletTransaction.user_id == user_id)
                .order_by(WalletTransaction.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {
        "balance": Decimal(str(wallet.balance)),
        "currency": wallet.currency,
        "status": wallet.status.value,
        "can_withdraw": False,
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
