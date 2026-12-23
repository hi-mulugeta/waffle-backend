from datetime import datetime
from pydantic import BaseModel


class NotifyWinnerOut(BaseModel):
    product_id: int
    winner_user_id: int
    notified_at: str
    claim_deadline: str | None
    already_notified: bool
    resent: bool = False
    sms_sent: bool
    sms_provider: str | None = None
    sms_message_id: str | None = None


class WinOut(BaseModel):
    product_id: int
    product_title: str
    product_status: str
    draw_id: int
    winning_spot_id: int | None
    drawn_at: datetime
    claim_deadline: datetime | None
    claimed_at: datetime | None
    notified_at: datetime | None
    claim_status: str
    delivery_status: str | None


class ClaimOut(BaseModel):
    product_id: int
    claimed_at: datetime
    message: str


class RedrawOut(BaseModel):
    product_id: int
    winner_user_id: int
    winning_spot_id: int | None
    algorithm: str
    seed: str
    redraw_count: int
    redrawn_at: datetime
