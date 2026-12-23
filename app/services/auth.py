import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models import User, OtpCode, UserStatus, UserRole


def _hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def create_jwt(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.role.value,
        "exp": datetime.now(timezone.utc)
        + timedelta(seconds=settings.JWT_EXPIRES_SECONDS),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_jwt(token: str) -> dict | None:
    try:
        return jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except JWTError:
        return None


async def request_otp(db: AsyncSession, phone: str) -> tuple[str, bool, int]:
    """Returns (otp_code, is_new_user, expires_in). Logs OTP to console (mock SMS)."""
    # Rate limit: max N requests in window
    window_start = datetime.now(timezone.utc) - timedelta(
        seconds=settings.OTP_RATE_LIMIT_WINDOW
    )
    count = (
        await db.execute(
            select(func.count())
            .select_from(OtpCode)
            .where(OtpCode.phone == phone, OtpCode.created_at >= window_start)
        )
    ).scalar_one()
    if count >= settings.OTP_RATE_LIMIT_MAX:
        raise PermissionError("Too many OTP requests. Try again later.")

    user = (
        await db.execute(select(User).where(User.phone == phone))
    ).scalar_one_or_none()
    is_new = user is None

    code = f"{secrets.randbelow(1_000_000):06d}"
    otp = OtpCode(
        phone=phone,
        code_hash=_hash_otp(code),
        expires_at=datetime.now(timezone.utc)
        + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    # Invalidate any previous unconsumed OTPs for this phone
    await db.execute(
        update(OtpCode)
        .where(OtpCode.phone == phone, OtpCode.consumed == False)
        .values(consumed=True)
    )
    db.add(otp)
    await db.commit()

    from app.services.sms import get_sms_provider

    provider = get_sms_provider()
    try:
        await provider.send(
            phone,
            f"Your Waffle verification code is {code}. It expires in {settings.OTP_TTL_SECONDS // 60} minutes.",
        )
    except Exception as e:
        # Don't fail the request if SMS fails — log and let user retry.
        # For dev (mock), this never triggers.
        print(f"[SMS] provider error for {phone}: {e}")
        raise PermissionError("SMS provider failed — try again")
    return code, is_new, settings.OTP_TTL_SECONDS


async def verify_otp(db: AsyncSession, phone: str, otp_code: str) -> User:
    now = datetime.now(timezone.utc)
    otp = (
        await db.execute(
            select(OtpCode)
            .where(
                OtpCode.phone == phone,
                OtpCode.consumed == False,
                OtpCode.expires_at > now,
            )
            .order_by(OtpCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if not otp:
        raise ValueError("No valid OTP found. Request a new one.")

    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        raise PermissionError("Too many attempts. Request a new OTP.")

    otp.attempts += 1
    if _hash_otp(otp_code) != otp.code_hash:
        await db.commit()
        raise ValueError("Invalid OTP")

    otp.consumed = True

    user = (
        await db.execute(select(User).where(User.phone == phone))
    ).scalar_one_or_none()
    if user is None:
        user = User(phone=phone, status=UserStatus.ACTIVE, role=UserRole.USER)
        db.add(user)
        await db.flush()
    elif user.status == UserStatus.PENDING:
        user.status = UserStatus.ACTIVE

    await db.commit()
    await db.refresh(user)
    return user


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    return (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
