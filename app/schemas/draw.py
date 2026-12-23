from datetime import datetime
from pydantic import BaseModel


class DrawOut(BaseModel):
    draw_id: int
    product_id: int
    winner_user_id: int
    winning_spot_id: int | None
    algorithm: str
    seed: str
    audit_snapshot: dict
    drawn_at: datetime
    claim_deadline: datetime | None = None
    claimed_at: datetime | None = None
    notified_at: datetime | None = None


class DrawVerifyOut(BaseModel):
    verified: bool
    published_winner_user_id: int
    recomputed_winner_user_id: int
    algorithm: str
    seed: str
    message: str
