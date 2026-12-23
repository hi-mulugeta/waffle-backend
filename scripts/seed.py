"""Seed an admin user and demo products.
Usage: python -m scripts.seed
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from app.core.database import async_session
from app.models import User, UserRole, UserStatus, Product, ProductStatus, DrawRule


async def main():
    async with async_session() as db:
        # --- Admin user ---
        admin_phone = "+251911000001"
        admin = (
            await db.execute(select(User).where(User.phone == admin_phone))
        ).scalar_one_or_none()
        if not admin:
            admin = User(
                phone=admin_phone,
                name="Waffle Admin",
                city="Addis Ababa",
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
            )
            db.add(admin)
            await db.flush()
            print(f"Created admin: {admin_phone}")
        else:
            print(f"Admin already exists: {admin_phone}")

        # --- Demo products (one per rule) ---
        now = datetime.now(timezone.utc)
        start = now - timedelta(hours=1)
        end = now + timedelta(days=2)

        demos = [
            {
                "title": "5L Cooking Oil",
                "category": "oil",
                "description": "Premium sunflower oil.",
                "retail_value": Decimal("850.00"),
                "draw_rule": DrawRule.RANDOM,
                "game_config": {
                    "total_spots": 100,
                    "spot_price": 50,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
            },
            {
                "title": "Sheep (Bahir Dar pickup)",
                "category": "sheep",
                "description": "Healthy ram, delivered in Bahir Dar.",
                "retail_value": Decimal("12000.00"),
                "city_scope": "Bahir Dar",
                "draw_rule": DrawRule.WEIGHTED,
                "game_config": {
                    "ticket_price": 100,
                    "max_tickets_per_user": 200,
                    "min_tickets_to_enter": 1,
                },
            },
            {
                "title": "Running Shoes",
                "category": "shoes",
                "description": "Answer the question to enter.",
                "retail_value": Decimal("3500.00"),
                "draw_rule": DrawRule.SKILL,
                "game_config": {
                    "question": "What is 17 × 23?",
                    "answer_hash": __import__("hashlib").sha256(b"391").hexdigest(),
                    "max_attempts": 3,
                    "entry_fee": 20,
                    "max_entries_per_user": 5,
                },
            },
        ]

        for d in demos:
            exists = (
                await db.execute(select(Product).where(Product.title == d["title"]))
            ).scalar_one_or_none()
            if exists:
                print(f"Product already exists: {d['title']}")
                continue
            p = Product(
                title=d["title"],
                description=d["description"],
                category=d["category"],
                retail_value=d["retail_value"],
                draw_rule=d["draw_rule"],
                game_config=d["game_config"],
                city_scope=d.get("city_scope"),
                start_at=start,
                end_at=end,
                status=ProductStatus.ACTIVE,
            )
            db.add(p)
            print(f"Created product: {d['title']}")

        await db.commit()
        print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(main())
