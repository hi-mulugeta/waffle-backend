from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import require_admin
from app.models import User, Testimonial
from app.schemas.testimonial import (
    TestimonialCreateIn,
    TestimonialUpdateIn,
    TestimonialOut,
)
from app.services.audit import log_action
from app.models import AuditAction

router = APIRouter(tags=["testimonials"])


def _out(t: Testimonial) -> TestimonialOut:
    return TestimonialOut(
        id=t.id,
        product_id=t.product_id,
        winner_user_id=t.winner_user_id,
        display_name=t.display_name,
        city=t.city,
        quote=t.quote,
        photo_url=t.photo_url,
        product_image_url=t.product_image_url,
        is_published=t.is_published,
        created_at=t.created_at,
    )


@router.get(
    "/testimonials",
    response_model=list[TestimonialOut],
    summary="List published testimonials (public)",
    description="Public endpoint. Returns only published testimonials, newest first.",
)
async def list_testimonials(
    db: AsyncSession = Depends(get_db),
    limit: int = Query(12, ge=1, le=50),
):
    rows = (
        (
            await db.execute(
                select(Testimonial)
                .where(Testimonial.is_published == True)
                .order_by(Testimonial.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [_out(t) for t in rows]


@router.post(
    "/testimonials",
    response_model=TestimonialOut,
    status_code=201,
    summary="Create testimonial (admin)",
    description="Create a winner testimonial. Shown on the homepage when published.",
)
async def create_testimonial(
    body: TestimonialCreateIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    t = Testimonial(**body.model_dump())
    db.add(t)
    await db.commit()
    await log_action(
        db,
        admin.id,
        AuditAction.TESTIMONIAL_CREATE,
        "testimonial",
        t.id,
        {
            "product_id": t.product_id,
            "display_name": t.display_name,
            "is_published": t.is_published,
        },
    )
    await db.commit()
    await db.refresh(t)
    return _out(t)


@router.patch(
    "/testimonials/{testimonial_id}",
    response_model=TestimonialOut,
    summary="Update testimonial (admin)",
)
async def update_testimonial(
    testimonial_id: int,
    body: TestimonialUpdateIn,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    t = (
        await db.execute(select(Testimonial).where(Testimonial.id == testimonial_id))
    ).scalar_one_or_none()
    if not t:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Testimonial not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(t, field, value)
    db.add(t)
    await db.commit()
    await log_action(
        db,
        admin.id,
        AuditAction.TESTIMONIAL_UPDATE,
        "testimonial",
        t.id,
        {"fields": list(body.model_dump(exclude_unset=True).keys())},
    )
    await db.commit()
    await db.refresh(t)
    return _out(t)
    await db.refresh(t)
    return _out(t)


@router.delete(
    "/testimonials/{testimonial_id}",
    status_code=204,
    summary="Delete testimonial (admin)",
)
async def delete_testimonial(
    testimonial_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    t = (
        await db.execute(select(Testimonial).where(Testimonial.id == testimonial_id))
    ).scalar_one_or_none()
    if not t:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Testimonial not found")
    await db.delete(t)
    await db.commit()
    await log_action(
        db,
        admin.id,
        AuditAction.TESTIMONIAL_DELETE,
        "testimonial",
        testimonial_id,
        {"display_name": t.display_name, "product_id": t.product_id},
    )
    await db.commit()
    return None
    return None
