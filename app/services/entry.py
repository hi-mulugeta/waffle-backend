from datetime import datetime, timedelta, timezone
from decimal import Decimal
from alembic.util import status
from sqlalchemy import select, func, update, delete
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Spot, SpotStatus, Product, Payment, PaymentStatus, DrawRule

RESERVATION_TTL_MINUTES = 10

import hashlib, secrets
from app.schemas.entry import EntryCreateOut, EntryOut, PaymentOut, MyEntriesOut
from app.models import Wallet, WalletStatus
from app.services import wallet as wallet_service
from datetime import datetime, timezone
from app.models import WalletTransactionType
from fastapi import Body, HTTPException


def _mock_checkout_url(payment_id: int) -> str:
    return f"http://127.0.0.1:8000/payments/mock/{payment_id}"


async def _create_payment(
    db, user_id, product_id, amount: Decimal, method: str = "chapa"
) -> Payment:
    """Create a payment for the given method.
    For 'wallet': check balance, debit immediately, mark payment SUCCESS.
    For 'chapa' (default): create pending payment as before."""
    if method == "wallet":
        # check balance and debit within the current transaction
        wallet = await wallet_service.get_locked_wallet(db, user_id)
        if wallet.status == WalletStatus.FROZEN:
            raise PermissionError("Wallet is frozen")
        if Decimal(str(wallet.balance)) < amount:
            raise PermissionError(
                f"Insufficient wallet balance: you have {wallet.balance} ETB, need {amount} ETB"
            )
        p = Payment(
            user_id=user_id,
            product_id=product_id,
            amount=amount,
            currency="ETB",
            provider="wallet",
            status=PaymentStatus.SUCCESS,
            confirmed_at=datetime.now(timezone.utc),
        )
        db.add(p)
        await db.flush()
        # debit wallet + write ledger (ref to payment)
        await wallet_service.debit_wallet(
            db,
            user_id,
            amount,
            tx_type=WalletTransactionType.PAYMENT,
            ref_type="payment",
            ref_id=p.id,
            reason=f"Entry payment for product {product_id}",
            created_by=None,
        )
        return p
    else:
        # chapa (or mock) — pending as before
        p = Payment(
            user_id=user_id,
            product_id=product_id,
            amount=amount,
            currency="ETB",
            provider="chapa",
            status=PaymentStatus.PENDING,
        )
        db.add(p)
        await db.flush()
        return p


async def _check_city_eligibility(product: Product, user_city: str | None):
    if product.city_scope and product.city_scope != user_city:
        raise PermissionError(
            f"This product is only open to users in {product.city_scope}"
        )


async def _count_user_paid_entries(db, product_id, user_id) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(Spot)
            .where(
                Spot.product_id == product_id,
                Spot.user_id == user_id,
                Spot.status.in_([SpotStatus.RESERVED, SpotStatus.PAID]),
            )
        )
    ).scalar_one()


async def create_random_entries(
    db, product, user, spot_numbers: list[int], payment_method: str = "chapa"
) -> EntryCreateOut:
    cfg = product.game_config
    total_spots = cfg["total_spots"]
    max_per_user = cfg["max_spots_per_user"]
    one_per_user = cfg.get("one_spot_per_user", False)
    spot_price = Decimal(str(cfg["spot_price"]))

    for n in spot_numbers:
        if n < 1 or n > total_spots:
            raise ValueError(f"Spot number {n} is out of range (1..{total_spots})")

    existing = (
        (
            await db.execute(
                select(Spot.spot_number).where(
                    Spot.product_id == product.id,
                    Spot.spot_number.in_(spot_numbers),
                    Spot.status.in_([SpotStatus.RESERVED, SpotStatus.PAID]),
                )
            )
        )
        .scalars()
        .all()
    )
    if existing:
        raise ValueError(f"Spots already taken: {sorted(existing)}")

    current_count = await _count_user_paid_entries(db, product.id, user.id)
    if one_per_user and (current_count > 0 or len(spot_numbers) > 1):
        raise ValueError("Only one spot per user allowed")
    if current_count + len(spot_numbers) > max_per_user:
        raise ValueError(
            f"Max {max_per_user} spots per user (you have {current_count})"
        )

    amount = spot_price * len(spot_numbers)
    payment = await _create_payment(
        db, user.id, product.id, amount, method=payment_method
    )

    expires_at = None
    spots = []
    if payment_method == "wallet":
        # spots are paid immediately — no expiry
        for n in spot_numbers:
            s = Spot(
                product_id=product.id,
                user_id=user.id,
                spot_number=n,
                status=SpotStatus.PAID,
                payment_id=payment.id,
                purchased_at=datetime.now(timezone.utc),
            )
            db.add(s)
            spots.append(s)
        await db.commit()
        for s in spots:
            await db.refresh(s)
        await db.refresh(payment)
    else:
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=RESERVATION_TTL_MINUTES
        )
        for n in spot_numbers:
            s = Spot(
                product_id=product.id,
                user_id=user.id,
                spot_number=n,
                status=SpotStatus.RESERVED,
                payment_id=payment.id,
                reservation_expires_at=expires_at,
            )
            db.add(s)
            spots.append(s)
        await db.commit()
        for s in spots:
            await db.refresh(s)
        await db.refresh(payment)

    out_payment = None
    if payment_method == "wallet":
        # wallet payment is already SUCCESS, no checkout_url, no expiry
        out_payment = PaymentOut(
            payment_id=payment.id,
            amount=payment.amount,
            currency=payment.currency,
            provider=payment.provider,
            checkout_url=None,
            expires_at=None,
        )
    else:
        out_payment = PaymentOut(
            payment_id=payment.id,
            amount=payment.amount,
            currency=payment.currency,
            provider=payment.provider,
            checkout_url=payment.checkout_url,
            expires_at=expires_at,
        )

    msg = (
        f"Paid {len(spots)} spot(s) with wallet."
        if payment_method == "wallet"
        else f"Reserved {len(spots)} spot(s). Complete payment within {RESERVATION_TTL_MINUTES} minutes."
    )

    return EntryCreateOut(
        entries=[
            EntryOut(
                spot_id=s.id,
                spot_number=s.spot_number,
                status=s.status.value,
                payment_required=(payment_method != "wallet"),
            )
            for s in spots
        ],
        payment=out_payment,
        message=msg,
    )


async def create_weighted_entries(
    db, product, user, ticket_count: int, payment_method: str = "chapa"
) -> EntryCreateOut:
    cfg = product.game_config
    max_per_user = cfg["max_tickets_per_user"]
    ticket_price = Decimal(str(cfg["ticket_price"]))

    current_count = await _count_user_paid_entries(db, product.id, user.id)
    if current_count + ticket_count > max_per_user:
        raise ValueError(
            f"Max {max_per_user} tickets per user (you have {current_count})"
        )

    amount = ticket_price * ticket_count
    payment = await _create_payment(
        db, user.id, product.id, amount, method=payment_method
    )

    # sequential spot_number starting after the current max
    max_num = (
        await db.execute(
            select(func.coalesce(func.max(Spot.spot_number), 0)).where(
                Spot.product_id == product.id
            )
        )
    ).scalar_one()

    expires_at = None
    spots = []
    if payment_method == "wallet":
        for i in range(ticket_count):
            s = Spot(
                product_id=product.id,
                user_id=user.id,
                spot_number=max_num + i + 1,
                status=SpotStatus.PAID,
                payment_id=payment.id,
                purchased_at=datetime.now(timezone.utc),
            )
            db.add(s)
            spots.append(s)
        await db.commit()
        for s in spots:
            await db.refresh(s)
        await db.refresh(payment)
    else:
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=RESERVATION_TTL_MINUTES
        )
        for i in range(ticket_count):
            s = Spot(
                product_id=product.id,
                user_id=user.id,
                spot_number=max_num + i + 1,
                status=SpotStatus.RESERVED,
                payment_id=payment.id,
                reservation_expires_at=expires_at,
            )
            db.add(s)
            spots.append(s)
        await db.commit()
        for s in spots:
            await db.refresh(s)
        await db.refresh(payment)

    out_payment = PaymentOut(
        payment_id=payment.id,
        amount=payment.amount,
        currency=payment.currency,
        provider=payment.provider,
        checkout_url=None if payment_method == "wallet" else payment.checkout_url,
        expires_at=None if payment_method == "wallet" else expires_at,
    )

    msg = (
        f"Paid {ticket_count} ticket(s) with wallet."
        if payment_method == "wallet"
        else f"Reserved {ticket_count} ticket(s). Complete payment within {RESERVATION_TTL_MINUTES} minutes."
    )

    return EntryCreateOut(
        entries=[
            EntryOut(
                spot_id=s.id,
                spot_number=s.spot_number,
                status=s.status.value,
                payment_required=(payment_method != "wallet"),
            )
            for s in spots
        ],
        payment=out_payment,
        message=msg,
    )


async def create_skill_entry(
    db, product, user, answer: str, payment_method: str = "chapa"
) -> EntryCreateOut:
    from app.models import SkillAttempt

    cfg = product.game_config
    max_attempts = cfg["max_attempts"]
    max_entries = cfg["max_entries_per_user"]
    entry_fee = Decimal(str(cfg.get("entry_fee", 0)))
    answer_hash = cfg["answer_hash"]

    # attempts so far
    attempts = (
        await db.execute(
            select(func.count())
            .select_from(SkillAttempt)
            .where(
                SkillAttempt.product_id == product.id, SkillAttempt.user_id == user.id
            )
        )
    ).scalar_one()
    if attempts >= max_attempts:
        raise PermissionError(f"Max {max_attempts} attempts reached")

    submitted_hash = hashlib.sha256(answer.strip().encode()).hexdigest()
    is_correct = submitted_hash == answer_hash

    attempt = SkillAttempt(
        product_id=product.id,
        user_id=user.id,
        submitted_hash=submitted_hash,
        is_correct=is_correct,
        attempt_no=attempts + 1,
    )
    db.add(attempt)

    if not is_correct:
        await db.commit()
        return EntryCreateOut(
            entries=[],
            payment=None,
            message="Wrong answer. Try again.",
            correct=False,
            attempts_remaining=max_attempts - (attempts + 1),
        )

    # correct — check entry cap
    current_entries = (
        await db.execute(
            select(func.count())
            .select_from(Spot)
            .where(
                Spot.product_id == product.id,
                Spot.user_id == user.id,
                Spot.status.in_([SpotStatus.RESERVED, SpotStatus.PAID]),
            )
        )
    ).scalar_one()
    if current_entries >= max_entries:
        await db.commit()
        return EntryCreateOut(
            entries=[],
            payment=None,
            message=f"Correct, but you already have {max_entries} entries (max).",
            correct=True,
            attempts_remaining=max_attempts - (attempts + 1),
        )

    # Free skill entry — no payment
    if entry_fee == 0:
        s = Spot(
            product_id=product.id,
            user_id=user.id,
            spot_number=None,
            status=SpotStatus.PAID,
            payment_id=None,
            purchased_at=datetime.now(timezone.utc),
        )
        db.add(s)
        await db.commit()
        await db.refresh(s)
        return EntryCreateOut(
            entries=[
                EntryOut(
                    spot_id=s.id,
                    spot_number=None,
                    status=s.status.value,
                    payment_required=False,
                )
            ],
            payment=None,
            message="Correct! Entry created.",
            correct=True,
            attempts_remaining=max_attempts - (attempts + 1),
        )

    # Paid skill entry — create payment via the method-specific helper
    payment = await _create_payment(
        db, user.id, product.id, entry_fee, method=payment_method
    )

    if payment_method == "wallet":
        s = Spot(
            product_id=product.id,
            user_id=user.id,
            spot_number=None,
            status=SpotStatus.PAID,
            payment_id=payment.id,
            purchased_at=datetime.now(timezone.utc),
        )
        db.add(s)
        await db.commit()
        await db.refresh(s)
        await db.refresh(payment)
        return EntryCreateOut(
            entries=[
                EntryOut(
                    spot_id=s.id,
                    spot_number=None,
                    status=s.status.value,
                    payment_required=False,
                )
            ],
            payment=PaymentOut(
                payment_id=payment.id,
                amount=payment.amount,
                currency=payment.currency,
                provider=payment.provider,
                checkout_url=None,
                expires_at=None,
            ),
            message=f"Correct! Entry created. Paid {entry_fee} ETB from wallet.",
            correct=True,
            attempts_remaining=max_attempts - (attempts + 1),
        )
    else:
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=RESERVATION_TTL_MINUTES
        )
        s = Spot(
            product_id=product.id,
            user_id=user.id,
            spot_number=None,
            status=SpotStatus.RESERVED,
            payment_id=payment.id,
            reservation_expires_at=expires_at,
        )
        db.add(s)
        await db.commit()
        await db.refresh(s)
        await db.refresh(payment)
        return EntryCreateOut(
            entries=[
                EntryOut(
                    spot_id=s.id,
                    spot_number=None,
                    status=s.status.value,
                    payment_required=True,
                )
            ],
            payment=PaymentOut(
                payment_id=payment.id,
                amount=payment.amount,
                currency=payment.currency,
                provider=payment.provider,
                checkout_url=payment.checkout_url,
                expires_at=expires_at,
            ),
            message="Correct! Entry created. Complete payment.",
            correct=True,
            attempts_remaining=max_attempts - (attempts + 1),
        )


async def get_my_entries(db, product_id, user_id) -> MyEntriesOut:
    rows = (
        (
            await db.execute(
                select(Spot)
                .where(Spot.product_id == product_id, Spot.user_id == user_id)
                .order_by(Spot.id)
            )
        )
        .scalars()
        .all()
    )

    total_paid = Decimal("0")
    if rows:
        paid_payment_ids = [
            s.payment_id for s in rows if s.payment_id and s.status == SpotStatus.PAID
        ]
        if paid_payment_ids:
            total_paid = (
                await db.execute(
                    select(func.coalesce(func.sum(Payment.amount), 0)).where(
                        Payment.id.in_(paid_payment_ids)
                    )
                )
            ).scalar_one()

    entries = [
        {
            "spot_id": s.id,
            "spot_number": s.spot_number,
            "status": s.status.value,
            "purchased_at": s.purchased_at.isoformat() if s.purchased_at else None,
        }
        for s in rows
    ]
    return MyEntriesOut(
        entries=entries, total_tickets=len(rows), total_paid=Decimal(str(total_paid))
    )


async def release_expired_reservations(db: AsyncSession, product_id: int | None = None):
    """Mark expired reserved spots as refunded (so they free up) and their payments as failed."""
    now = datetime.now(timezone.utc)
    q = select(Spot).where(
        Spot.status == SpotStatus.RESERVED,
        Spot.reservation_expires_at.is_not(None),
        Spot.reservation_expires_at < now,
    )
    if product_id:
        q = q.where(Spot.product_id == product_id)
    expired = (await db.execute(q)).scalars().all()
    if not expired:
        return 0

    payment_ids = [s.payment_id for s in expired if s.payment_id]
    for s in expired:
        s.status = SpotStatus.REFUNDED
        s.reservation_expires_at = None

    if payment_ids:
        await db.execute(
            update(Payment)
            .where(Payment.id.in_(payment_ids))
            .values(status=PaymentStatus.FAILED)
        )
    await db.commit()
    return len(expired)
