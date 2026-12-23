from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, Field


class RandomEntryIn(BaseModel):
    spot_numbers: list[int] = Field(min_length=1, max_length=50)


class WeightedEntryIn(BaseModel):
    ticket_count: int = Field(ge=1, le=50000)


class SkillEntryIn(BaseModel):
    answer: str = Field(min_length=1, max_length=500)


class EntryOut(BaseModel):
    spot_id: int
    spot_number: int | None
    status: str
    payment_required: bool


class PaymentOut(BaseModel):
    payment_id: int
    amount: Decimal
    currency: str
    provider: str
    checkout_url: str | None
    expires_at: datetime | None = None


class EntryCreateOut(BaseModel):
    entries: list[EntryOut] = []
    payment: PaymentOut | None = None
    message: str
    correct: bool | None = None  # skill only
    attempts_remaining: int | None = None  # skill only


class MyEntriesOut(BaseModel):
    entries: list[dict]
    total_tickets: int
    total_paid: Decimal
