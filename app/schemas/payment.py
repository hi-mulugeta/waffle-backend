from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel


class PaymentDetailOut(BaseModel):
    payment_id: int
    product_id: int
    amount: Decimal
    currency: str
    provider: str
    status: str
    checkout_url: str | None
    provider_ref: str | None
    created_at: datetime
    confirmed_at: datetime | None


class PaymentConfirmOut(BaseModel):
    payment_id: int
    status: str
    spots_confirmed: int
    already_confirmed: bool
