from datetime import datetime
from pydantic import BaseModel, Field


class TestimonialCreateIn(BaseModel):
    product_id: int
    winner_user_id: int
    display_name: str = Field(min_length=1, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    quote: str = Field(min_length=1, max_length=1000)
    photo_url: str | None = Field(default=None, max_length=500)
    product_image_url: str | None = Field(default=None, max_length=500)
    is_published: bool = True


class TestimonialUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    quote: str | None = Field(default=None, max_length=1000)
    photo_url: str | None = Field(default=None, max_length=500)
    product_image_url: str | None = Field(default=None, max_length=500)
    is_published: bool | None = None


class TestimonialOut(BaseModel):
    id: int
    product_id: int
    winner_user_id: int
    display_name: str
    city: str | None
    quote: str
    photo_url: str | None
    product_image_url: str | None
    is_published: bool
    created_at: datetime
