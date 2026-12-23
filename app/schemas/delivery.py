from datetime import datetime
from pydantic import BaseModel, Field
from app.models import DeliveryStatus


class DeliveryCreateIn(BaseModel):
    status: DeliveryStatus = DeliveryStatus.SCHEDULED
    city: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=1000)


class DeliveryOut(BaseModel):
    delivery_id: int
    product_id: int
    winner_user_id: int
    status: str
    city: str | None
    address: str | None
    phone: str | None
    notes: str | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime
