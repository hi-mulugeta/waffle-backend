from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.config import settings
from app.core.deps import get_current_user
from app.models import User
from app.schemas.auth import (
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    TokenOut,
    UserOut,
    UserUpdateIn,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/otp/request",
    response_model=OtpRequestOut,
    summary="Request OTP",
    description="Send a one-time password to an Ethiopian phone number. Rate-limited to 3 per 15 minutes.",
)
async def request_otp(body: OtpRequestIn, db: AsyncSession = Depends(get_db)):
    try:
        _, is_new, ttl = await auth_service.request_otp(db, body.phone)
    except PermissionError as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=str(e))
    return OtpRequestOut(message="OTP sent", expires_in_seconds=ttl, is_new_user=is_new)


@router.post(
    "/otp/verify",
    response_model=TokenOut,
    summary="Verify OTP and issue JWT",
    description="Verify the OTP and return a JWT access token plus the user profile.",
)
async def verify_otp(body: OtpVerifyIn, db: AsyncSession = Depends(get_db)):
    try:
        user = await auth_service.verify_otp(db, body.phone, body.otp)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=str(e))
    token = auth_service.create_jwt(user)
    return TokenOut(
        access_token=token,
        expires_in=settings.JWT_EXPIRES_SECONDS,
        user=UserOut.model_validate(user),
    )


@router.get(
    "/me",
    response_model=UserOut,
    summary="Get current user",
    description="Return the authenticated user's profile.",
)
async def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.patch(
    "/me",
    response_model=UserOut,
    summary="Update profile",
    description="Update name and/or city. City must be in the supported list.",
)
async def update_me(
    body: UserUpdateIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.city is not None and body.city not in settings.VALID_CITIES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"City '{body.city}' is not supported. Valid cities: {', '.join(settings.VALID_CITIES)}",
        )
    if body.name is not None:
        user.name = body.name
    if body.city is not None:
        user.city = body.city
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)
