from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.core.database import engine, Base
from app.core.config import settings
from app.api import auth as auth_router
from app.api import products as products_router
from app.api import entries as entries_router
from app.api import payments as payments_router
from app.api import draw as draw_router
from app.api import delivery as delivery_router
from app.api import me as me_router
from fastapi.middleware.cors import CORSMiddleware
from app.api import testimonials as testimonials_router
import asyncio
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.core.rate_limit import rate_limit_middleware
from app.api import claims as claims_router
from app.api import wallet as wallet_router
from app.api import admin_wallet as admin_wallet_router
from app.api import stats as stats_router
from app.api import verify as verify_router
from app.api import notifications as notifications_router
from app.api import admin as admin_router
from app.api import analytics as analytics_router
from app.api import dev as dev_router
from app.api import sms as sms_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Start scheduler
    from app.services.scheduler import run_periodic

    task = asyncio.create_task(
        run_periodic(interval_seconds=settings.SCHEDULER_INTERVAL_SECONDS)
    )

    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://waffle-frontend-livid.vercel.app",
        "https://196.190.212.135:54464",
        "https://framing-hierarchy-such-prohibited.trycloudflare.com",
        "https://waffle-12nuvseqh-mulugeta-meharis-projects.vercel.app",
        "https://waffle-backend-rxcm.onrender.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router.router)
app.include_router(products_router.router)

app.include_router(entries_router.router)
app.include_router(payments_router.router)
app.include_router(draw_router.router)
app.include_router(delivery_router.router)
app.include_router(me_router.router)
app.middleware("http")(rate_limit_middleware)

app.include_router(claims_router.router)
app.include_router(stats_router.router)
app.include_router(sms_router.router)
app.include_router(testimonials_router.router)
app.include_router(wallet_router.router)
app.include_router(admin_wallet_router.router)
app.include_router(verify_router.router)
app.include_router(notifications_router.router)
app.include_router(admin_router.router)
app.include_router(analytics_router.router)
app.include_router(dev_router.router)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": _status_to_code(exc.status_code),
                "message": (
                    exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                ),
                "details": None,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "details": exc.errors(),
            }
        },
    )


def _status_to_code(status_code: int) -> str:
    return {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        410: "GONE",
        422: "UNPROCESSABLE_ENTITY",
        429: "TOO_MANY_REQUESTS",
        500: "INTERNAL_ERROR",
        503: "SERVICE_UNAVAILABLE",
    }.get(status_code, "ERROR")


@app.get("/health")
async def health():
    return {"status": "ok"}
