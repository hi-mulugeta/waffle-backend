from datetime import datetime
from pydantic import BaseModel, Field, field_validator
import re

PHONE_RE = re.compile(r"^\+251[79]\d{8}$")


class OtpRequestIn(BaseModel):
    phone: str = Field(examples=["+251911234567"])

    @field_validator("phone")
    def validate_phone(cls, v):
        if not PHONE_RE.match(v):
            raise ValueError(
                "Phone must be Ethiopian E.164: +2519XXXXXXXX or +2517XXXXXXXX"
            )
        return v


class OtpRequestOut(BaseModel):
    message: str
    expires_in_seconds: int
    is_new_user: bool


class OtpVerifyIn(BaseModel):
    phone: str
    otp: str = Field(min_length=6, max_length=6)


class UserOut(BaseModel):
    id: int
    phone: str
    name: str | None
    city: str | None
    role: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    city: str | None = None
