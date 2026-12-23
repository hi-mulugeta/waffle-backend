import hashlib
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select
from app.core.database import get_db
from datetime import datetime, timedelta, timezone
from app.core.deps import get_current_user, get_optional_user, require_admin
from app.models import (
    AuditAction,
    Product,
    User,
    ProductStatus,
    DrawRule,
    Draw,
    Spot,
    SpotStatus,
)
from app.schemas.product import (
    ProductCreate,
    ProductUpdate,
    ProductReactivateIn,
    ProductListItem,
    ProductDetail,
    ProductListOut,
    TakenSpotsOut,
    RandomConfig,
    WeightedConfig,
    SkillConfig,
)
import json
from decimal import Decimal
from app.services import product as product_service
from app.services import entry as entry_service
from app.services.audit import log_action

router = APIRouter(prefix="/products", tags=["products"])


def _json_safe(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


def _serialize_item(p: Product, counts: dict) -> ProductListItem:
    return ProductListItem(
        id=p.id,
        title=p.title,
        category=p.category,
        retail_value=p.retail_value,
        image_url=p.image_url,
        status=p.status,
        city_scope=p.city_scope,
        draw_rule=p.draw_rule,
        start_at=p.start_at,
        end_at=p.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        time_remaining_seconds=product_service.time_remaining_seconds(p),
        refunded_at=p.refunded_at,
        refund_reason=p.refund_reason,
    )


@router.get(
    "",
    response_model=ProductListOut,
    summary="List products",
    description="Public discovery endpoint with filters. Defaults to active products.",
)
async def list_products(
    status: str = Query(
        "active", description="draft|active|closed|drawn|delivered|all"
    ),
    category: str | None = None,
    city: str | None = None,
    rule: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    items, total = await product_service.list_products(
        db,
        status=status,
        category=category,
        city=city,
        rule=rule,
        page=page,
        page_size=page_size,
    )
    out = []
    for p in items:
        counts = await product_service.compute_counts(db, p)
        out.append(_serialize_item(p, counts))
    return ProductListOut(items=out, page=page, page_size=page_size, total=total)


@router.get("/search", summary="Search products (public)")
async def search_products(
    q: str = Query(..., min_length=1),
    category: str | None = None,
    city: str | None = None,
    status: str = "active",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text

    # base filter
    q_base = select(Product).where(
        text("search_vector @@ plainto_tsquery('english', :q)").bindparams(q=q)
    )
    if status != "all":
        q_base = q_base.where(Product.status == ProductStatus(status))
    if category:
        q_base = q_base.where(Product.category == category)
    if city:
        q_base = q_base.where(
            (Product.city_scope.is_(None)) | (Product.city_scope == city)
        )
    total = (
        await db.execute(select(func.count()).select_from(q_base.subquery()))
    ).scalar_one()
    q_base = (
        q_base.order_by(Product.end_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = (await db.execute(q_base)).scalars().all()
    # reuse _serialize_item
    out = []
    for p in items:
        counts = await product_service.compute_counts(db, p)
        out.append(_serialize_item(p, counts))
    return {"items": out, "page": page, "page_size": page_size, "total": total}


@router.get("/{product_id}/similar", summary="Similar products (public)")
async def similar_products(
    product_id: int,
    limit: int = Query(6, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    rows = (
        (
            await db.execute(
                select(Product)
                .where(
                    Product.category == p.category,
                    Product.id != p.id,
                    Product.status == ProductStatus.ACTIVE,
                )
                .order_by(Product.end_at.asc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            _serialize_item(x, await product_service.compute_counts(db, x))
            for x in rows
        ]
    }


@router.get(
    "/{product_id}",
    response_model=ProductDetail,
    summary="Get product detail",
    description="Full product detail including the authenticated user's own entries (if authenticated) and draw info (if drawn).",
)
async def get_product(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")

    counts = await product_service.compute_counts(db, p)
    my_entries = (
        await product_service.get_user_entries(db, p.id, user.id) if user else []
    )

    draw_obj = (
        await db.execute(select(Draw).where(Draw.product_id == p.id))
    ).scalar_one_or_none()
    draw_info = None
    if draw_obj:
        draw_info = {
            "draw_id": draw_obj.id,
            "winner_user_id": draw_obj.winner_user_id,
            "algorithm": draw_obj.algorithm,
            "seed": draw_obj.seed,
            "drawn_at": draw_obj.drawn_at.isoformat(),
        }

    return ProductDetail(
        id=p.id,
        title=p.title,
        description=p.description,
        category=p.category,
        retail_value=p.retail_value,
        image_url=p.image_url,
        status=p.status,
        city_scope=p.city_scope,
        draw_rule=p.draw_rule,
        game_config=p.game_config,
        start_at=p.start_at,
        end_at=p.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        my_entries=my_entries,
        draw=draw_info,
        refunded_at=p.refunded_at,
        refund_reason=p.refund_reason,
    )


@router.get(
    "/{product_id}/taken-spots",
    response_model=TakenSpotsOut,
    summary="List globally taken spot numbers",
    description="Public endpoint returning all spot numbers currently paid or actively reserved by ANY user for a product.",
)
async def get_taken_spots(
    product_id: int,
    db: AsyncSession = Depends(get_db),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")

    await entry_service.release_expired_reservations(db, product_id)

    rows = (
        await db.execute(
            select(Spot.spot_number, Spot.status).where(
                Spot.product_id == product_id,
                Spot.spot_number.is_not(None),
                Spot.status.in_([SpotStatus.PAID, SpotStatus.RESERVED]),
            )
        )
    ).all()

    paid = sorted(
        {int(num) for num, st in rows if st == SpotStatus.PAID and num is not None}
    )
    reserved = sorted(
        {int(num) for num, st in rows if st == SpotStatus.RESERVED and num is not None}
    )
    taken = sorted(set(paid) | set(reserved))

    return TakenSpotsOut(
        product_id=product_id,
        taken=taken,
        paid=paid,
        reserved=reserved,
    )


@router.post(
    "",
    response_model=ProductDetail,
    status_code=201,
    summary="Create product (admin)",
    description="Create a product with rule-specific game_config. Created in draft status.",
)
async def create_product(
    body: ProductCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    config = _json_safe(body.game_config.model_dump())
    # For skill: hash the answer, never store plaintext
    if body.draw_rule == DrawRule.SKILL:
        answer = config.pop("answer")
        config["answer_hash"] = hashlib.sha256(answer.encode()).hexdigest()

    p = Product(
        title=body.title,
        description=body.description,
        category=body.category,
        retail_value=body.retail_value,
        image_url=body.image_url,
        city_scope=body.city_scope,
        start_at=body.start_at,
        end_at=body.end_at,
        draw_rule=body.draw_rule,
        game_config=config,
        status=ProductStatus.DRAFT,
    )
    db.add(p)
    await db.commit()
    await log_action(
        db,
        admin.id,
        AuditAction.PRODUCT_CREATE,
        "product",
        p.id,
        {"title": p.title, "draw_rule": p.draw_rule.value},
    )
    await db.commit()
    await db.refresh(p)

    counts = await product_service.compute_counts(db, p)
    return ProductDetail(
        id=p.id,
        title=p.title,
        description=p.description,
        category=p.category,
        retail_value=p.retail_value,
        image_url=p.image_url,
        status=p.status,
        city_scope=p.city_scope,
        draw_rule=p.draw_rule,
        game_config=p.game_config,
        start_at=p.start_at,
        end_at=p.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        my_entries=[],
        draw=None,
    )



@router.patch(
    "/{product_id}",
    response_model=ProductDetail,
    summary="Update product (admin)",
    description="Update mutable metadata before the draw. Not allowed once closed/drawn/delivered.",
)
async def update_product(
    product_id: int,
    body: ProductUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    if p.status in (ProductStatus.CLOSED, ProductStatus.DRAWN, ProductStatus.DELIVERED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Cannot modify product in status '{p.status.value}'",
        )

    if body.title is not None:
        p.title = body.title
    if body.description is not None:
        p.description = body.description
    if body.image_url is not None:
        p.image_url = body.image_url
    if body.end_at is not None:
        if body.end_at <= p.start_at:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="end_at must be after start_at",
            )
        p.end_at = body.end_at

    db.add(p)
    await db.commit()

    await db.refresh(p)
    await log_action(
        db,
        admin.id,
        AuditAction.PRODUCT_UPDATE,
        "product",
        p.id,
        {"fields": list(body.model_dump(exclude_unset=True).keys())},
    )
    await db.commit()

    counts = await product_service.compute_counts(db, p)
    return ProductDetail(
        id=p.id,
        title=p.title,
        description=p.description,
        category=p.category,
        retail_value=p.retail_value,
        image_url=p.image_url,
        status=p.status,
        city_scope=p.city_scope,
        draw_rule=p.draw_rule,
        game_config=p.game_config,
        start_at=p.start_at,
        end_at=p.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        my_entries=[],
        draw=None,
    )



@router.post(
    "/{product_id}/activate",
    response_model=ProductDetail,
    summary="Activate product (admin)",
    description="Move a draft product to active.",
)
async def activate_product(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    if p.status != ProductStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Only draft products can be activated (current: {p.status.value})",
        )

    p.status = ProductStatus.ACTIVE
    db.add(p)
    await db.commit()
    await log_action(db, admin.id, AuditAction.PRODUCT_ACTIVATE, "product", p.id, {})
    await db.commit()
    await db.refresh(p)

    counts = await product_service.compute_counts(db, p)
    return ProductDetail(
        id=p.id,
        title=p.title,
        description=p.description,
        category=p.category,
        retail_value=p.retail_value,
        image_url=p.image_url,
        status=p.status,
        city_scope=p.city_scope,
        draw_rule=p.draw_rule,
        game_config=p.game_config,
        start_at=p.start_at,
        end_at=p.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        my_entries=[],
        draw=None,
    )



@router.post(
    "/{product_id}/reactivate",
    response_model=ProductDetail,
    status_code=201,
    summary="Reactivate closed waffle as new (admin)",
    description="Relist a closed/drawn/delivered product as a brand-new waffle so it can start selling again while preserving the original record's audit history.",
)
async def reactivate_product(
    product_id: int,
    body: ProductReactivateIn | None = None,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    original = await product_service.get_product_or_none(db, product_id)
    if not original:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    if original.status == ProductStatus.ACTIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Product is already active",
        )

    now = datetime.now(timezone.utc)
    start_at = body.start_at if body and body.start_at else now
    end_at = body.end_at if body and body.end_at else (start_at + timedelta(days=7))
    if end_at <= start_at:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_at must be after start_at",
        )

    new_status = (
        ProductStatus.ACTIVE if (body is None or body.activate) else ProductStatus.DRAFT
    )

    relisted = Product(
        title=original.title,
        description=original.description,
        category=original.category,
        retail_value=original.retail_value,
        image_url=original.image_url,
        city_scope=original.city_scope,
        created_by=admin.id,
        start_at=start_at,
        end_at=end_at,
        draw_rule=original.draw_rule,
        game_config=dict(original.game_config or {}),
        status=new_status,
    )
    db.add(relisted)
    await db.commit()
    await db.refresh(relisted)

    counts = await product_service.compute_counts(db, relisted)
    return ProductDetail(
        id=relisted.id,
        title=relisted.title,
        description=relisted.description,
        category=relisted.category,
        retail_value=relisted.retail_value,
        image_url=relisted.image_url,
        status=relisted.status,
        city_scope=relisted.city_scope,
        draw_rule=relisted.draw_rule,
        game_config=relisted.game_config,
        start_at=relisted.start_at,
        end_at=relisted.end_at,
        spots_total=counts["spots_total"],
        spots_taken=counts["spots_taken"],
        spots_remaining=counts["spots_remaining"],
        my_entries=[],
        draw=None,
    )


@router.delete(
    "/{product_id}",
    summary="Delete product (admin)",
    description="Safely delete a draft or closed product with no entries, payments, or draw.",
)
async def delete_product(
    product_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    from app.models import Payment, Refund, Testimonial

    p = await product_service.get_product_or_none(db, product_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Product not found")
    if p.status not in (ProductStatus.DRAFT, ProductStatus.CLOSED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Cannot delete product in status '{p.status.value}'",
        )

    spot_count = (
        await db.execute(
            select(func.count()).select_from(Spot).where(Spot.product_id == product_id)
        )
    ).scalar_one()
    payment_count = (
        await db.execute(
            select(func.count())
            .select_from(Payment)
            .where(Payment.product_id == product_id)
        )
    ).scalar_one()
    draw_count = (
        await db.execute(
            select(func.count()).select_from(Draw).where(Draw.product_id == product_id)
        )
    ).scalar_one()
    refund_count = (
        await db.execute(
            select(func.count())
            .select_from(Refund)
            .where(Refund.product_id == product_id)
        )
    ).scalar_one()
    testimonial_count = (
        await db.execute(
            select(func.count())
            .select_from(Testimonial)
            .where(Testimonial.product_id == product_id)
        )
    ).scalar_one()

    if any([spot_count, payment_count, draw_count, refund_count, testimonial_count]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Cannot delete a product with existing entries, payments, draws, refunds, or testimonials",
        )

    await db.delete(p)
    await db.commit()
    return {"product_id": product_id, "deleted": True}
