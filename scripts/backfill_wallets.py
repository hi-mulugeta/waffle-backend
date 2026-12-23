"""Create a wallet for every user who doesn't have one.
Run once after the wallets migration: python -m scripts.backfill_wallets
"""

import asyncio
from sqlalchemy import select
from app.core.database import async_session
from app.models import User, Wallet


async def main():
    async with async_session() as db:
        users = (await db.execute(select(User))).scalars().all()
        created = 0
        for u in users:
            existing = (
                await db.execute(select(Wallet).where(Wallet.user_id == u.id))
            ).scalar_one_or_none()
            if not existing:
                db.add(Wallet(user_id=u.id, balance=0, currency="ETB"))
                created += 1
        await db.commit()
        print(f"Backfill complete: created {created} wallets for {len(users)} users")


if __name__ == "__main__":
    asyncio.run(main())
