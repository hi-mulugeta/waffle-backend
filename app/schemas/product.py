from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, Field, model_validator
from app.models import DrawRule, ProductStatus

# --- Rule-specific game configs (discriminated union) ---


class RandomConfig(BaseModel):
    total_spots: int = Field(gt=0, le=10_000_000)
    spot_price: Decimal = Field(gt=0)
    max_spots_per_user: int = Field(gt=0)
    one_spot_per_user: bool = False


class WeightedConfig(BaseModel):
    ticket_price: Decimal = Field(gt=0)
    max_tickets_per_user: int = Field(gt=0)
    min_tickets_to_enter: int = Field(ge=1, default=1)


class SkillConfig(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(
        min_length=1, max_length=200
    )  # plaintext in; hashed before storage
    max_attempts: int = Field(ge=1, le=10, default=3)
    entry_fee: Decimal = Field(ge=0, default=0)
    max_entries_per_user: int = Field(ge=1, default=5)


# --- Product create/update ---


class ProductCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    category: str = Field(min_length=1, max_length=50)
    retail_value: Decimal = Field(gt=0)
    image_url: str | None = None
    city_scope: str | None = None
    start_at: datetime
    end_at: datetime
    draw_rule: DrawRule
    game_config: RandomConfig | WeightedConfig | SkillConfig

    @model_validator(mode="after")
    def validate_rule_config(self):
        mapping = {
            DrawRule.RANDOM: RandomConfig,
            DrawRule.WEIGHTED: WeightedConfig,
            DrawRule.SKILL: SkillConfig,
        }
        expected = mapping[self.draw_rule]
        if not isinstance(self.game_config, expected):
            raise ValueError(
                f"game_config for rule '{self.draw_rule.value}' must be {expected.__name__}"
            )
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class ProductUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    image_url: str | None = None
    end_at: datetime | None = None


# --- Product output ---


class SpotCounts(BaseModel):
    spots_total: int | None
    spots_taken: int
    spots_remaining: int | None


class ProductListItem(BaseModel):
    id: int
    title: str
    category: str
    retail_value: Decimal
    image_url: str | None
    status: ProductStatus
    city_scope: str | None
    draw_rule: DrawRule
    start_at: datetime
    end_at: datetime
    spots_total: int | None
    spots_taken: int
    spots_remaining: int | None
    time_remaining_seconds: int
    refunded_at: datetime | None = None
    refund_reason: str | None = None


class ProductDetail(BaseModel):
    id: int
    title: str
    description: str | None
    category: str
    retail_value: Decimal
    image_url: str | None
    status: ProductStatus
    city_scope: str | None
    draw_rule: DrawRule
    game_config: dict
    start_at: datetime
    end_at: datetime
    spots_total: int | None
    spots_taken: int
    spots_remaining: int | None
    my_entries: list[dict] = []
    draw: dict | None = None
    refunded_at: datetime | None = None
    refund_reason: str | None = None


class ProductReactivateIn(BaseModel):
    start_at: datetime | None = None
    end_at: datetime | None = None
    activate: bool = True


class TakenSpotsOut(BaseModel):
    product_id: int
    taken: list[int]
    paid: list[int]
    reserved: list[int]


class ProductListOut(BaseModel):
    items: list[ProductListItem]
    page: int
    page_size: int
    total: int
