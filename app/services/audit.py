from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import AuditLog, AuditAction, User


async def log_action(
    db: AsyncSession,
    actor_id: int | None,
    action: AuditAction,
    entity_type: str,
    entity_id: int | None = None,
    payload: dict | None = None,
) -> AuditLog:
    """Record an admin action. Caller should commit (or this participates in the tx)."""
    a = AuditLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        payload=payload or {},
    )
    db.add(a)
    await db.flush()
    return a


async def list_audit_log(
    db: AsyncSession,
    actor_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    date_from=None,
    date_to=None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    q = select(AuditLog, User.name, User.phone).join(
        User, User.id == AuditLog.actor_id, isouter=True
    )
    if actor_id is not None:
        q = q.where(AuditLog.actor_id == actor_id)
    if action:
        q = q.where(AuditLog.action == AuditAction(action))
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        q = q.where(AuditLog.entity_id == entity_id)
    if date_from is not None:
        q = q.where(AuditLog.created_at >= date_from)
    if date_to is not None:
        q = q.where(AuditLog.created_at <= date_to)

    total = (
        await db.execute(select(func.count()).select_from(q.subquery()))
    ).scalar_one()
    q = (
        q.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(q)).all()

    return {
        "items": [
            {
                "id": a.id,
                "actor_id": a.actor_id,
                "actor_name": name,
                "actor_phone": phone,
                "action": a.action.value,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "payload": a.payload,
                "created_at": a.created_at,
            }
            for a, name, phone in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
    }
