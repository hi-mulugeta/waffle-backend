import hmac
import hashlib
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models import Payment, PaymentStatus
from app.services.payment import confirm_payment, fail_payment


async def initialize_transaction(payment: Payment, user_phone: str) -> str:
    """Call Chapa initialize endpoint, return checkout_url."""
    sep = "&" if "?" in settings.CHAPA_RETURN_URL else "?"
    return_url = (
        f"{settings.CHAPA_RETURN_URL}{sep}payment_id={payment.id}&tx_ref=waffle-{payment.id}"
    )
    payload = {
        "amount": str(payment.amount),
        "currency": "ETB",
        "email": "seblemehari2@gmail.com",
        "first_name": "Waffle",
        "last_name": "User",
        "phone_number": user_phone.replace("+251", "0"),
        "tx_ref": f"waffle-{payment.id}",
        "callback_url": settings.CHAPA_CALLBACK_URL,
        "return_url": return_url,
    }
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{settings.CHAPA_BASE_URL}/transaction/initialize",
            json=payload,
            headers={"Authorization": f"Bearer {settings.CHAPA_SECRET_KEY}"},
        )
    data = resp.json()
    if data.get("status") != "success":
        raise RuntimeError(data.get("message", "Chapa init failed"))
    return data["data"]["checkout_url"]


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify x-chapa-signature: HMAC-SHA256 of raw body using webhook secret."""
    if not signature_header:
        return False
    expected = hmac.new(
        settings.CHAPA_WEBHOOK_SECRET.encode(),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


async def verify_transaction(tx_ref: str) -> dict:
    """Server-side verify before confirming payment."""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{settings.CHAPA_BASE_URL}/transaction/verify/{tx_ref}",
            headers={"Authorization": f"Bearer {settings.CHAPA_SECRET_KEY}"},
        )
    return resp.json()
