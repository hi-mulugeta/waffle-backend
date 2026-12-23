import time
from collections import defaultdict
from fastapi import Request
from fastapi.responses import JSONResponse

# {key: [timestamps]}
_hits: dict[str, list[float]] = defaultdict(list)
WINDOW_SECONDS = 60
MAX_REQUESTS = 100


async def rate_limit_middleware(request: Request, call_next):
    # Key by user id if present, else by client IP
    key = request.client.host if request.client else "unknown"
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        # Cheap: use token prefix as key (not decoded, but unique enough)
        key = auth[:40]

    now = time.time()
    _hits[key] = [t for t in _hits[key] if now - t < WINDOW_SECONDS]
    if len(_hits[key]) >= MAX_REQUESTS:
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "TOO_MANY_REQUESTS",
                    "message": f"Rate limit: {MAX_REQUESTS} requests per {WINDOW_SECONDS}s",
                    "details": None,
                }
            },
        )
    _hits[key].append(now)
    return await call_next(request)
