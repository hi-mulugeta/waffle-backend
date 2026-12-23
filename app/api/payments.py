from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.config import settings
from app.core.deps import get_current_user
from app.models import Payment, PaymentStatus, User
from app.schemas.payment import PaymentDetailOut, PaymentConfirmOut
from app.services import payment as payment_service
from fastapi import Request
from app.services import chapa as chapa_service

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get(
    "/{payment_id}",
    response_model=PaymentDetailOut,
    summary="Get payment status",
    description="Fetch the current state of a payment. Poll this from the frontend after redirecting to Chapa.",
)
async def get_payment(
    payment_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    p = (
        await db.execute(select(Payment).where(Payment.id == payment_id))
    ).scalar_one_or_none()
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if p.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Not your payment")

    # Proactively verify pending Chapa payments so localhost/delayed webhooks
    # never leave the user stuck on "Confirming payment..."
    if p.status == PaymentStatus.PENDING and p.provider == "chapa" and p.provider_ref:
        try:
            verify = await chapa_service.verify_transaction(p.provider_ref)
            v_status = (
                (verify.get("data") or {}).get("status")
                or verify.get("status")
                or ""
            ).lower()
            if verify.get("status") == "success" and v_status == "success":
                await payment_service.confirm_payment(db, p.id)
                await db.refresh(p)
            elif v_status in ("failed", "cancelled", "canceled"):
                await payment_service.fail_payment(
                    db, p.id, reason=f"chapa verify: {v_status}"
                )
                await db.refresh(p)
        except Exception as e:
            print(f"[CHAPA] polling verify error for {p.provider_ref}: {e}")

    return PaymentDetailOut(
        payment_id=p.id,
        product_id=p.product_id,
        amount=p.amount,
        currency=p.currency,
        provider=p.provider,
        status=p.status.value,
        checkout_url=p.checkout_url,
        provider_ref=p.provider_ref,
        created_at=p.created_at,
        confirmed_at=p.confirmed_at,
    )


# --- Dev-only mock confirmation (remove in production) ---


@router.get(
    "/mock/{payment_id}/confirm",
    response_model=PaymentConfirmOut,
    summary="[DEV] Simulate payment success",
    description="Development helper: marks a payment as successful without a real provider. Disabled when APP_ENV=production.",
)
async def mock_confirm(
    payment_id: int,
    db: AsyncSession = Depends(get_db),
):
    payment = (
        await db.execute(select(Payment).where(Payment.id == payment_id))
    ).scalar_one_or_none()
    if not payment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.provider == "chapa":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Payment is using Chapa; use the Chapa flow, not mock",
        )
    if settings.APP_ENV == "production":
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="Not available in production"
        )
    try:
        result = await payment_service.confirm_payment(db, payment_id)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))
    return PaymentConfirmOut(**result)


@router.post("/chapa/webhook")
async def chapa_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw_body = await request.body()
    sig = request.headers.get("x-chapa-signature")
    if not chapa_service.verify_webhook_signature(raw_body, sig):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    event = await request.json()
    tx_ref = event.get("tx_ref") or event.get("trx_ref", "")
    if not tx_ref.startswith("waffle-"):
        return {"status": "ignored"}

    payment_id = int(tx_ref.replace("waffle-", ""))

    # Webhook payload already carries status — trust it after signature verification
    webhook_status = (event.get("status") or "").lower()
    if webhook_status != "success":
        await payment_service.fail_payment(
            db, payment_id, reason=f"webhook status: {webhook_status}"
        )
        return {"status": "failed"}

    # Optionally verify with Chapa, but tolerate transient non-SUCCESS
    try:
        verify = await chapa_service.verify_transaction(tx_ref)
        v_status = (verify.get("data", {}).get("status") or "").upper()
        if v_status and v_status != "SUCCESS":
            # Re-check once after a short delay before failing
            import asyncio

            await asyncio.sleep(2)
            verify = await chapa_service.verify_transaction(tx_ref)
            v_status = (verify.get("data", {}).get("status") or "").upper()
            if v_status != "SUCCESS":
                await payment_service.fail_payment(
                    db, payment_id, reason=f"verify: {v_status}"
                )
                return {"status": "failed"}
    except Exception as e:
        # Verification call failed — trust the signed webhook, don't fail the payment
        print(f"[CHAPA] verify error for {tx_ref}: {e}")

    await payment_service.confirm_payment(db, payment_id)
    return {"status": "ok"}


@router.post("/chapa/initiate/{payment_id}")
async def chapa_initiate(
    payment_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    payment = (
        await db.execute(select(Payment).where(Payment.id == payment_id))
    ).scalar_one_or_none()
    if not payment or payment.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.status != PaymentStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Payment not pending")

    checkout_url = await chapa_service.initialize_transaction(payment, user.phone)
    payment.checkout_url = checkout_url
    payment.provider = "chapa"
    payment.provider_ref = f"waffle-{payment.id}"
    db.add(payment)
    await db.commit()
    return {"checkout_url": checkout_url, "payment_id": payment.id}


from fastapi.responses import HTMLResponse


@router.get("/chapa/callback")
async def chapa_callback(trx_ref: str | None = None, status: str | None = None):
    """Chapa browser callback — GET redirect after checkout.
    No signature; just show a simple page. The webhook is the source of truth."""
    return {
        "trx_ref": trx_ref,
        "status": status,
        "message": "Payment callback received. Check your payment status.",
    }


@router.get("/chapa/return", response_class=HTMLResponse)
async def chapa_return():
    """Landing page after Chapa checkout."""
    return HTMLResponse(
        "<h2>Payment complete.</h2><p>You can close this tab and return to the app.</p>"
    )
