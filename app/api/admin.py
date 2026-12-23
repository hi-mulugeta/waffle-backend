from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import require_admin
from app.models import (
    User,
    UserRole,
    Product,
    ProductStatus,
    Spot,
    SpotStatus,
    Payment,
    PaymentStatus,
    Draw,
    Refund,
    Wallet,
    WalletStatus,
    Delivery,
    DeliveryStatus,
    AuditLog,
    Notification,
)
from app.services import audit as audit_service

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/dashboard", summary="Admin dashboard stats")
async def dashboard(
    db: AsyncSession = Depends(get_db), admin: User = Depends(require_admin)
):
    today_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    total_users = (
        await db.execute(select(func.count()).select_from(User))
    ).scalar_one()
    new_users_today = (
        await db.execute(
            select(func.count()).select_from(User).where(User.created_at >= today_start)
        )
    ).scalar_one()

    active_products = (
        await db.execute(
            select(func.count())
            .select_from(Product)
            .where(Product.status == ProductStatus.ACTIVE)
        )
    ).scalar_one()

    entries_today = (
        await db.execute(
            select(func.count())
            .select_from(Spot)
            .where(Spot.status == SpotStatus.PAID, Spot.purchased_at >= today_start)
        )
    ).scalar_one()

    revenue_today = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.status == PaymentStatus.SUCCESS,
                Payment.confirmed_at >= today_start,
            )
        )
    ).scalar_one()

    refunds_today = (
        await db.execute(
            select(func.coalesce(func.sum(Refund.amount), 0)).where(
                Refund.created_at >= today_start
            )
        )
    ).scalar_one()

    frozen_wallets = (
        await db.execute(
            select(func.count())
            .select_from(Wallet)
            .where(Wallet.status == WalletStatus.FROZEN)
        )
    ).scalar_one()

    pending_draws = (
        await db.execute(
            select(func.count())
            .select_from(Product)
            .where(Product.status == ProductStatus.CLOSED)
        )
    ).scalar_one()

    pending_deliveries = (
        await db.execute(
            select(func.count())
            .select_from(Delivery)
            .where(Delivery.status != DeliveryStatus.DELIVERED)
        )
    ).scalar_one()

    unread_notifications = (
        await db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.is_read.is_(False))
        )
    ).scalar_one()

    return {
        "total_users": total_users,
        "new_users_today": new_users_today,
        "active_products": active_products,
        "entries_today": entries_today,
        "revenue_today_etb": str(revenue_today),
        "refunds_today_etb": str(refunds_today),
        "frozen_wallets": frozen_wallets,
        "pending_draws": pending_draws,
        "pending_deliveries": pending_deliveries,
        "unread_notifications": unread_notifications,
    }


@router.get("/users", summary="User list with counts (admin)")
async def list_users(
    status: str | None = None,
    city: str | None = None,
    role: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    q = select(User)
    if status:
        q = q.where(User.status == status)
    if city:
        q = q.where(User.city == city)
    if role:
        q = q.where(User.role == UserRole(role))

    total = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()
    q = (
        q.order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    users = (await db.execute(q)).scalars().all()

    items = []
    for u in users:
        entries_count = (
            await db.execute(
                select(func.count())
                .select_from(Spot)
                .where(Spot.user_id == u.id, Spot.status == SpotStatus.PAID)
            )
        ).scalar_one()
        wins_count = (
            await db.execute(
                select(func.count())
                .select_from(Draw)
                .where(Draw.winner_user_id == u.id)
            )
        ).scalar_one()
        wallet = (
            await db.execute(select(Wallet).where(Wallet.user_id == u.id))
        ).scalar_one_or_none()

        items.append(
            {
                "id": u.id,
                "phone": u.phone,
                "name": u.name,
                "city": u.city,
                "role": u.role.value,
                "status": u.status.value,
                "created_at": u.created_at,
                "paid_entries": entries_count,
                "wins": wins_count,
                "wallet_balance": str(wallet.balance) if wallet else "0.00",
                "wallet_status": wallet.status.value if wallet else None,
            }
        )

    return {"items": items, "page": page, "page_size": page_size, "total": total}


@router.get("/audit-log", summary="Admin audit log")
async def audit_log(
    actor_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    return await audit_service.list_audit_log(
        db,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
