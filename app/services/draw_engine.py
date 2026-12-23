import hashlib
import hmac
import secrets
from dataclasses import dataclass
from app.models import DrawRule


@dataclass
class DrawResult:
    winner_user_id: int
    winning_spot_id: int | None
    algorithm: str
    seed: str
    audit_snapshot: dict


def _deterministic_index(seed: str, n: int) -> int:
    digest = hmac.new(seed.encode(), str(n).encode(), hashlib.sha256).digest()
    return int.from_bytes(digest[:8], "big") % n


def draw_winner(product, paid_spots, seed: str | None = None) -> DrawResult:
    seed = seed or secrets.token_hex(32)
    rule = DrawRule(product.draw_rule)

    if rule in (DrawRule.RANDOM, DrawRule.SKILL):
        return _draw_uniform(product, paid_spots, seed)
    if rule == DrawRule.WEIGHTED:
        return _draw_weighted(product, paid_spots, seed)
    raise ValueError(f"Unknown rule: {rule}")


def _draw_uniform(product, spots, seed) -> DrawResult:
    spots = sorted(spots, key=lambda s: s.id)
    idx = _deterministic_index(seed, len(spots))
    winner = spots[idx]
    return DrawResult(
        winner_user_id=winner.user_id,
        winning_spot_id=winner.id,
        algorithm="uniform",
        seed=seed,
        audit_snapshot={
            "rule": product.draw_rule.value if hasattr(product.draw_rule, "value") else str(product.draw_rule).lower(),
            "n_entries": len(spots),
            "entry_ids": [s.id for s in spots],
            "index": idx,
            "winner_spot_id": winner.id,
        },
    )


def _draw_weighted(product, spots, seed) -> DrawResult:
    by_user: dict[int, list] = {}
    for s in sorted(spots, key=lambda s: s.id):
        by_user.setdefault(s.user_id, []).append(s)

    users = sorted(by_user.keys())
    weights = [len(by_user[u]) for u in users]
    total = sum(weights)

    digest = hmac.new(seed.encode(), str(total).encode(), hashlib.sha256).digest()
    pick = int.from_bytes(digest[:8], "big") % total

    acc = 0
    winner_user = users[-1]
    for u, w in zip(users, weights):
        acc += w
        if pick < acc:
            winner_user = u
            break

    winner_spot = by_user[winner_user][0]
    return DrawResult(
        winner_user_id=winner_user,
        winning_spot_id=winner_spot.id,
        algorithm="weighted",
        seed=seed,
        audit_snapshot={
            "rule": "weighted",
            "total_tickets": total,
            "pick": pick,
            "user_ticket_counts": {str(u): len(by_user[u]) for u in users},
            "winner_user_id": winner_user,
        },
    )
