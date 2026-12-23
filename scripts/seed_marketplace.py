"""Rich marketplace seed script to bring Waffle to life for design & demos.
Idempotent: safe to run multiple times without creating duplicate records.
Usage: python -m scripts.seed_marketplace
"""

import asyncio
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from app.core.database import async_session
from app.models import (
    Delivery,
    DeliveryStatus,
    Draw,
    DrawRule,
    Product,
    ProductStatus,
    Spot,
    SpotStatus,
    Testimonial,
    User,
    UserRole,
    UserStatus,
)


async def get_or_create_user(db, phone: str, name: str, city: str, role=UserRole.USER):
    u = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
    if u:
        return u
    u = User(phone=phone, name=name, city=city, role=role, status=UserStatus.ACTIVE)
    db.add(u)
    await db.flush()
    return u


async def main():
    now = datetime.now(timezone.utc)
    async with async_session() as db:
        admin = await get_or_create_user(
            db, "+251911000001", "Waffle Admin", "Addis Ababa", UserRole.ADMIN
        )
        demo_users = [
            await get_or_create_user(db, "+251911100001", "Abebe Kebede", "Addis Ababa"),
            await get_or_create_user(db, "+251911100002", "Tigist Hailu", "Bahir Dar"),
            await get_or_create_user(db, "+251911100003", "Dawit Tesfaye", "Hawassa"),
            await get_or_create_user(db, "+251911100004", "Selamawit Bekele", "Adama"),
            await get_or_create_user(db, "+251911100005", "Yonas Girma", "Dire Dawa"),
            await get_or_create_user(db, "+251911100006", "Hanna Alemu", "Mekelle"),
        ]

        catalog = [
            {
                "title": "iPhone 15 Pro Max — 256GB",
                "description": "Brand new sealed Titanium iPhone 15 Pro Max with 1-year warranty and official Addis Ababa pickup or insured city delivery.",
                "category": "Electronics",
                "retail_value": Decimal("185000.00"),
                "image_url": "https://images.unsplash.com/photo-1695048133142-1a20484d2569?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=2),
                "end_at": now + timedelta(hours=18),
                "game_config": {
                    "total_spots": 100,
                    "spot_price": 1950,
                    "max_spots_per_user": 10,
                    "one_spot_per_user": False,
                },
                "paid_spots": [1, 3, 7, 9, 12, 14, 18, 21, 22, 25, 28, 30, 33, 37, 41, 42, 44, 47, 50, 52, 55, 58, 61, 63, 66, 70, 74, 77, 81, 84, 88, 92, 95, 99],
                "reserved_spots": [5, 19, 48, 72],
            },
            {
                "title": "MacBook Air M3 — 15 inch",
                "description": "Apple M3 chip, 16GB RAM, 512GB SSD. Ideal for developers, designers, and university students across Ethiopia.",
                "category": "Electronics",
                "retail_value": Decimal("210000.00"),
                "image_url": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.WEIGHTED,
                "start_at": now - timedelta(days=1),
                "end_at": now + timedelta(days=4),
                "game_config": {
                    "ticket_price": 250,
                    "max_tickets_per_user": 200,
                    "min_tickets_to_enter": 1,
                },
                "weighted_tickets": 123,
            },
            {
                "title": "Samsung 65\" Crystal UHD Smart TV",
                "description": "Ultra-sharp 4K HDR display with built-in streaming apps and wall mount included. Free delivery in Addis Ababa & Adama.",
                "category": "Electronics",
                "retail_value": Decimal("95000.00"),
                "image_url": "https://images.unsplash.com/photo-1593359677879-a4bb92f829d1?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=3),
                "end_at": now + timedelta(hours=42),
                "game_config": {
                    "total_spots": 80,
                    "spot_price": 1250,
                    "max_spots_per_user": 8,
                    "one_spot_per_user": False,
                },
                "paid_spots": [2, 4, 6, 8, 10, 11, 15, 16, 17, 20, 23, 24, 29, 31, 32, 34, 35, 36, 39, 40, 43, 45, 46, 49, 51, 53, 54, 56, 57, 60, 62, 64, 65, 67, 68, 69, 71, 73, 75, 76, 78, 79],
                "reserved_spots": [13, 38],
            },
            {
                "title": "Bajaj Boxer 150cc Motorcycle",
                "description": "Brand new commuter motorcycle with full registration paperwork included. Perfect for daily Addis & regional transport.",
                "category": "Vehicles",
                "retail_value": Decimal("295000.00"),
                "image_url": "https://images.unsplash.com/photo-1558981806-ec527fa84c39?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.WEIGHTED,
                "start_at": now - timedelta(days=4),
                "end_at": now + timedelta(days=9),
                "game_config": {
                    "ticket_price": 150,
                    "max_tickets_per_user": 500,
                    "min_tickets_to_enter": 2,
                },
                "weighted_tickets": 248,
            },
            {
                "title": "De'Longhi Espresso & Buna Bar",
                "description": "Bring Ethiopian café quality home with stainless steel steam wand, burr grinder, and 2kg freshly roasted Yirgacheffe beans.",
                "category": "Home",
                "retail_value": Decimal("48000.00"),
                "image_url": "https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": "Addis Ababa",
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=2),
                "end_at": now + timedelta(minutes=48),
                "game_config": {
                    "total_spots": 50,
                    "spot_price": 1000,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": [1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 23, 24, 25, 26, 28, 29, 30, 31, 32, 33, 34, 36, 37, 38, 39, 41, 42, 43, 44, 46, 47],
                "reserved_spots": [11, 27],
            },
            {
                "title": "21K Ethiopian Gold Pendant Set",
                "description": "Hand-crafted 21-karat traditional gold cross pendant with matching chain from certified Addis Ababa goldsmiths.",
                "category": "Jewelry",
                "retail_value": Decimal("68000.00"),
                "image_url": "https://images.unsplash.com/photo-1611591437281-460bfbe1220a?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=1),
                "end_at": now + timedelta(days=3),
                "game_config": {
                    "total_spots": 60,
                    "spot_price": 1200,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": [3, 5, 8, 12, 17, 21, 24, 29, 31, 36, 42, 45, 51, 55],
                "reserved_spots": [9],
            },
            {
                "title": "PlayStation 5 Slim + 2 Controllers",
                "description": "Complete PS5 Slim Disc Edition bundle with extra DualSense controller and FC 25 ready to play.",
                "category": "Electronics",
                "retail_value": Decimal("78000.00"),
                "image_url": "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.WEIGHTED,
                "start_at": now - timedelta(hours=14),
                "end_at": now + timedelta(days=5),
                "game_config": {
                    "ticket_price": 120,
                    "max_tickets_per_user": 150,
                    "min_tickets_to_enter": 1,
                },
                "weighted_tickets": 86,
            },
            {
                "title": "Handwoven Habesha Kemis Collection",
                "description": "Custom-tailored pure cotton Ethiopian ceremonial dress with authentic gold-threaded tibeb border.",
                "category": "Fashion",
                "retail_value": Decimal("24000.00"),
                "image_url": "https://images.unsplash.com/photo-1583391733956-6c78276477e2?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": "Hawassa",
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(hours=20),
                "end_at": now + timedelta(days=2),
                "game_config": {
                    "total_spots": 40,
                    "spot_price": 650,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": [1, 4, 7, 10, 14, 18, 22, 26, 30, 35, 39],
                "reserved_spots": [],
            },
            {
                "title": "Sony WH-1000XM5 Headphones",
                "description": "Industry-leading noise cancelling wireless headphones — perfect for Addis commutes and remote work.",
                "category": "Electronics",
                "retail_value": Decimal("36000.00"),
                "image_url": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.DELIVERED,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=14),
                "end_at": now - timedelta(days=8),
                "game_config": {
                    "total_spots": 40,
                    "spot_price": 950,
                    "max_spots_per_user": 4,
                    "one_spot_per_user": False,
                },
                "paid_spots": list(range(1, 31)),
                "winner_idx": 1,
                "winner_spot": 14,
            },
            {
                "title": "Apple Watch Series 10 — GPS",
                "description": "Sleek aluminum smartwatch with health tracking, ECG, and bright always-on OLED display.",
                "category": "Electronics",
                "retail_value": Decimal("42000.00"),
                "image_url": "https://images.unsplash.com/photo-1546868871-7041f2a55e12?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.DRAWN,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=10),
                "end_at": now - timedelta(days=3),
                "game_config": {
                    "total_spots": 50,
                    "spot_price": 850,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": list(range(1, 41)),
                "winner_idx": 2,
                "winner_spot": 27,
            },
            {
                "title": "Holiday Premium Family Food Basket",
                "description": "Complete festive bundle: 10L sunflower oil, 25kg teff, 5kg honey, spices, and organic roasted coffee.",
                "category": "Food",
                "retail_value": Decimal("18500.00"),
                "image_url": "https://images.unsplash.com/photo-1542838132-92c53300491e?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.DELIVERED,
                "city_scope": "Adama",
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=20),
                "end_at": now - timedelta(days=12),
                "game_config": {
                    "total_spots": 40,
                    "spot_price": 500,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": list(range(1, 36)),
                "winner_idx": 3,
                "winner_spot": 9,
            },
            {
                "title": "Nike Air Max Pulse Sneakers",
                "description": "Authentic limited-release running shoes with air cushioning — multiple sizes available on delivery.",
                "category": "Fashion",
                "retail_value": Decimal("15500.00"),
                "image_url": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.CLOSED,
                "city_scope": None,
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=6),
                "end_at": now - timedelta(hours=3),
                "game_config": {
                    "total_spots": 30,
                    "spot_price": 550,
                    "max_spots_per_user": 3,
                    "one_spot_per_user": False,
                },
                "paid_spots": list(range(1, 19)),
            },
            {
                "title": "Dyson V15 Cordless Vacuum",
                "description": "Laser-guided cordless home cleaning system with 60-minute battery life and full attachment kit.",
                "category": "Home",
                "retail_value": Decimal("62000.00"),
                "image_url": "https://images.unsplash.com/photo-1558317374-067fb5f30001?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": "Bahir Dar",
                "draw_rule": DrawRule.RANDOM,
                "start_at": now - timedelta(days=1),
                "end_at": now + timedelta(days=6),
                "game_config": {
                    "total_spots": 50,
                    "spot_price": 1300,
                    "max_spots_per_user": 5,
                    "one_spot_per_user": False,
                },
                "paid_spots": [2, 6, 11, 15, 22, 29, 34, 41, 48],
                "reserved_spots": [16],
            },
            {
                "title": "iPad Air 11\" M2 + Apple Pencil",
                "description": "Ultra-light tablet with M2 performance and Apple Pencil Pro for creative work, study, and streaming.",
                "category": "Electronics",
                "retail_value": Decimal("88000.00"),
                "image_url": "https://images.unsplash.com/photo-1544244015-0df4b3ffc6b0?auto=format&fit=crop&w=900&q=80",
                "status": ProductStatus.ACTIVE,
                "city_scope": None,
                "draw_rule": DrawRule.WEIGHTED,
                "start_at": now - timedelta(hours=8),
                "end_at": now + timedelta(days=5),
                "game_config": {
                    "ticket_price": 200,
                    "max_tickets_per_user": 100,
                    "min_tickets_to_enter": 1,
                },
                "weighted_tickets": 54,
            },
        ]

        created_products: dict[str, Product] = {}

        for idx, item in enumerate(catalog):
            existing = (
                await db.execute(select(Product).where(Product.title == item["title"]))
            ).scalar_one_or_none()
            if existing:
                created_products[item["title"]] = existing
                continue

            p = Product(
                title=item["title"],
                description=item["description"],
                category=item["category"],
                retail_value=item["retail_value"],
                image_url=item["image_url"],
                status=item["status"],
                city_scope=item["city_scope"],
                created_by=admin.id,
                start_at=item["start_at"],
                end_at=item["end_at"],
                draw_rule=item["draw_rule"],
                game_config=item["game_config"],
            )
            db.add(p)
            await db.flush()
            created_products[item["title"]] = p

            # Create spots
            winner_spot_obj = None
            if item["draw_rule"] == DrawRule.RANDOM:
                for i, num in enumerate(item.get("paid_spots", [])):
                    u = demo_users[i % len(demo_users)]
                    sp = Spot(
                        product_id=p.id,
                        user_id=u.id,
                        spot_number=num,
                        status=SpotStatus.PAID,
                        purchased_at=now - timedelta(hours=i + 1),
                    )
                    db.add(sp)
                    await db.flush()
                    if item.get("winner_spot") == num:
                        winner_spot_obj = sp
                for i, num in enumerate(item.get("reserved_spots", [])):
                    u = demo_users[(i + 2) % len(demo_users)]
                    sp = Spot(
                        product_id=p.id,
                        user_id=u.id,
                        spot_number=num,
                        status=SpotStatus.RESERVED,
                        reservation_expires_at=now + timedelta(minutes=8),
                    )
                    db.add(sp)
            else:
                count = item.get("weighted_tickets", 0)
                for i in range(1, count + 1):
                    u = demo_users[i % len(demo_users)]
                    db.add(
                        Spot(
                            product_id=p.id,
                            user_id=u.id,
                            spot_number=i,
                            status=SpotStatus.PAID,
                            purchased_at=now - timedelta(minutes=i * 5),
                        )
                    )

            # Create verifiable Draw & Delivery for drawn/delivered products
            if item["status"] in (ProductStatus.DRAWN, ProductStatus.DELIVERED):
                w_user = demo_users[item.get("winner_idx", 0)]
                seed = secrets.token_hex(16)
                eligible_rows = (
                    await db.execute(
                        select(Spot.id).where(
                            Spot.product_id == p.id, Spot.status == SpotStatus.PAID
                        )
                    )
                ).scalars().all()
                draw = Draw(
                    product_id=p.id,
                    winner_user_id=w_user.id,
                    winning_spot_id=winner_spot_obj.id if winner_spot_obj else None,
                    algorithm="sha256_deterministic_v1",
                    seed=seed,
                    audit_snapshot={
                        "rule": item["draw_rule"].value,
                        "eligible_spot_ids": list(eligible_rows),
                        "seed": seed,
                        "hash": hashlib.sha256(seed.encode()).hexdigest(),
                    },
                    drawn_at=item["end_at"] + timedelta(minutes=15),
                    claim_deadline=item["end_at"] + timedelta(days=7),
                    claimed_at=item["end_at"] + timedelta(hours=6),
                    notified_at=item["end_at"] + timedelta(minutes=18),
                )
                db.add(draw)
                if item["status"] == ProductStatus.DELIVERED:
                    db.add(
                        Delivery(
                            product_id=p.id,
                            winner_user_id=w_user.id,
                            status=DeliveryStatus.DELIVERED,
                            city=w_user.city,
                            address="Verified pickup & doorstep handover",
                            phone=w_user.phone,
                            delivered_at=item["end_at"] + timedelta(days=2),
                        )
                    )

        await db.commit()

        # Seed rich realistic published testimonials
        testimonial_seeds = [
            {
                "product_title": "Sony WH-1000XM5 Headphones",
                "winner": demo_users[1],
                "display_name": "Tigist H.",
                "city": "Bahir Dar",
                "quote": "I checked the SHA-256 seed myself right after the draw — every number matched. My Sony headphones arrived sealed in Bahir Dar within 48 hours!",
                "photo_url": "https://images.unsplash.com/photo-1531123897727-8f129e1688ce?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=300&q=80",
            },
            {
                "product_title": "Apple Watch Series 10 — GPS",
                "winner": demo_users[2],
                "display_name": "Dawit T.",
                "city": "Hawassa",
                "quote": "First time trying Waffle with my friends in Hawassa. Paying via Telebirr through Chapa took 20 seconds and I got my SMS win alert immediately.",
                "photo_url": "https://images.unsplash.com/photo-1506794778202-cad84cf45f1d?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1546868871-7041f2a55e12?auto=format&fit=crop&w=300&q=80",
            },
            {
                "product_title": "Holiday Premium Family Food Basket",
                "winner": demo_users[3],
                "display_name": "Selamawit B.",
                "city": "Adama",
                "quote": "Our whole family celebrated when the basket arrived before the holiday! Honest, transparent, and truly built for Ethiopian communities.",
                "photo_url": "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1542838132-92c53300491e?auto=format&fit=crop&w=300&q=80",
            },
            {
                "product_title": "Sony WH-1000XM5 Headphones",
                "winner": demo_users[4],
                "display_name": "Yonas G.",
                "city": "Dire Dawa",
                "quote": "Seeing every taken spot live before I pay gives me huge peace of mind. Easily the cleanest raffle platform in Ethiopia.",
                "photo_url": "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1695048133142-1a20484d2569?auto=format&fit=crop&w=300&q=80",
            },
            {
                "product_title": "Apple Watch Series 10 — GPS",
                "winner": demo_users[5],
                "display_name": "Hanna A.",
                "city": "Mekelle",
                "quote": "I love seeing my exact winning chance right inside the weighted ticket picker. No tricks, just pure transparency.",
                "photo_url": "https://images.unsplash.com/photo-1494790108377-be9c29b29330?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?auto=format&fit=crop&w=300&q=80",
            },
            {
                "product_title": "Holiday Premium Family Food Basket",
                "winner": demo_users[0],
                "display_name": "Abebe K.",
                "city": "Addis Ababa",
                "quote": "I used Lucky Pick and won! Customer support scheduled delivery the very next morning right to Bole.",
                "photo_url": "https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=300&q=80",
                "product_image_url": "https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?auto=format&fit=crop&w=300&q=80",
            },
        ]

        for ts in testimonial_seeds:
            p = created_products.get(ts["product_title"])
            if not p:
                continue
            exists = (
                await db.execute(
                    select(Testimonial).where(
                        Testimonial.display_name == ts["display_name"],
                        Testimonial.product_id == p.id,
                    )
                )
            ).scalar_one_or_none()
            if exists:
                continue
            db.add(
                Testimonial(
                    product_id=p.id,
                    winner_user_id=ts["winner"].id,
                    display_name=ts["display_name"],
                    city=ts["city"],
                    quote=ts["quote"],
                    photo_url=ts["photo_url"],
                    product_image_url=ts["product_image_url"],
                    is_published=True,
                )
            )

        await db.commit()
        print(f"Marketplace seed complete. Products tracked: {len(created_products)}")


if __name__ == "__main__":
    asyncio.run(main())
