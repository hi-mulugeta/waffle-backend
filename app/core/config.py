from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = (
        "postgresql://neondb_owner:npg_eH8FyVa2zliB@ep-falling-leaf-bgi2cihb-pooler.c-9.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    APP_NAME: str = "Waffle Backend"
    APP_ENV: str = "development"
    JWT_SECRET: str = "change-me-in-production"
    CHAPA_SECRET_KEY: str = "CHASECK_TEST-ybeASk4F521VXtnzAkmihZxPVH6qg7B0"
    CHAPA_WEBHOOK_SECRET: str = "let there be light"
    CHAPA_BASE_URL: str = "https://api.chapa.co/v1"
    CHAPA_CALLBACK_URL: str = (
        "https://visitor-scores-groove-hundred.trycloudflare.com/payments/chapa/callback"
    )
    CHAPA_RETURN_URL: str = (
        " https://framing-hierarchy-such-prohibited.trycloudflare.com/payments/chapa/return"
    )
    SMS_PROVIDER: str = "afromessage"  # mock | afromessage | geezsms
    SMS_API_KEY: str = (
        "eyJhbGciOiJIUzI1NiJ9.eyJpZGVudGlmaWVyIjoiU2xTYzdtY2VOQU1pV1RZYnlSd0ZtOFZxRDZLT0Fwa2giLCJleHAiOjE5NTU3MDk3NzcsImlhdCI6MTc5Nzk0MzM3NywianRpIjoiODlkMDhkZmUtNDI3NS00MzUyLTkxYTItMGNiNDBkYmFlODUwIn0.g-IvPAYlWkrX9BZjDYHLzBwE23x3maB7LJwSt2Cb6P4"
    )
    SMS_SENDER_ID: str = "Waffle"
    SMS_API_BASE_URL: str = (
        "https://api.afromessage.com/api/send"  # provider-specific base URL
    )
    SMS_RETURN_URL: str = (
        "https://visitor-scores-groove-hundred.trycloudflare.com/sms/afromessage/callback"
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRES_SECONDS: int = 86400
    SCHEDULER_INTERVAL_SECONDS: int = 60
    CLAIM_WINDOW_DAYS: int = 7
    OTP_TTL_SECONDS: int = 300
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RATE_LIMIT_WINDOW: int = 600  # 15 min
    OTP_RATE_LIMIT_MAX: int = 6
    VALID_CITIES: list[str] = [
        "Addis Ababa",
        "Bahir Dar",
        "Hawassa",
        "Mekelle",
        "Dire Dawa",
        "Adama",
    ]

    class Config:
        env_file = ".env"


settings = Settings()
#  "postgresql+psycopg2://postgres:Showmeariver%402030@localhost:5432/catenabible_am"
