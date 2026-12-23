import abc
import httpx
from app.core.config import settings


class SmsProvider(abc.ABC):
    @abc.abstractmethod
    async def send(self, phone: str, message: str) -> dict:
        """Send an SMS. Return {"provider": str, "message_id": str | None, "raw": dict}."""
        ...


class MockSmsProvider(SmsProvider):
    async def send(self, phone: str, message: str) -> dict:
        print(f"[SMS-MOCK] to {phone}: {message}")
        return {
            "provider": "mock",
            "message_id": None,
            "raw": {"phone": phone, "message": message},
        }


# class AfroMessageProvider(SmsProvider):
#     """Stub for AfroMessage (https://afromessage.com). Fill in endpoint/params when you have an account."""


#     async def send(self, phone: str, message: str) -> dict:
#         if not settings.SMS_API_KEY or not settings.SMS_API_BASE_URL:
#             raise RuntimeError(
#                 "AfroMessage provider not configured (SMS_API_KEY / SMS_API_BASE_URL)"
#             )
#         payload = {
#             "to": phone,
#             "message": message,
#             "from": settings.SMS_SENDER_ID,
#             "api_key": settings.SMS_API_KEY,
#         }
#         async with httpx.AsyncClient() as client:
#             resp = await client.post(
#                 f"{settings.SMS_API_BASE_URL}", json=payload, timeout=10
#             )
#         data = resp.json()
#         return {"provider": "afromessage", "message_id": data.get("id"), "raw": data}
# class AfroMessageProvider(SmsProvider):
#     async def send(self, phone: str, message: str) -> dict:
#         if not settings.SMS_API_KEY:
#             raise RuntimeError("AfroMessage provider not configured (SMS_API_KEY)")

#         url = "https://api.afromessage.com/api/send"
#         headers = {
#             "Authorization": f"Bearer {settings.SMS_API_KEY}",
#         }
#         params = {
#             "to": phone,  # e.g. +251942212422
#             "message": message,
#         }
#         # if settings.SMS_SENDER_ID:
#         #     params["sender"] = settings.SMS_SENDER_ID

#         async with httpx.AsyncClient() as client:
#             resp = await client.get(url, headers=headers, params=params, timeout=10)

#         print("AfroMessage status:", resp.status_code)
#         print("AfroMessage body:", repr(resp.text))  # Check raw response first

#         data = resp.json()
#         if data.get("acknowledge") != "success":
#             raise RuntimeError(f"AfroMessage error: {data.get('response')}")

#         return {
#             "provider": "afromessage",
#             "message_id": data.get("response", {}).get("message_id"),
#             "raw": data,
#         }


class AfroMessageProvider(SmsProvider):
    """AfroMessage HTTP API provider (https://afromessage.com).

    Requires:
      SMS_API_KEY    — AfroMessage API token
      SMS_SENDER_ID  — verified sender ID (e.g. "Waffle" or a short code)
      SMS_API_BASE_URL — optional, defaults to https://api.afromessage.com/api
    """

    async def send(self, phone: str, message: str) -> dict:
        if not settings.SMS_API_KEY:
            raise RuntimeError("AfroMessage: SMS_API_KEY is not set")
        if not settings.SMS_SENDER_ID:
            raise RuntimeError("AfroMessage: SMS_SENDER_ID is not set")

        base = settings.SMS_API_BASE_URL or "https://api.afromessage.com/api/send"

        # AfroMessage accepts local format (09XXXXXXXX) or international (2519XXXXXXXX)
        to_number = phone.lstrip("+")  # +251911234567 → 251911234567

        payload = {
            "to": to_number,
            # "from": settings.SMS_SENDER_ID,
            "message": message,
        }
        headers = {
            "Authorization": f"Bearer {settings.SMS_API_KEY}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(f"{base}", json=payload, headers=headers)

        try:
            data = resp.json()
        except Exception:
            raise RuntimeError(
                f"AfroMessage: non-JSON response ({resp.status_code}): {resp.text[:200]}"
            )

        if data.get("acknowledge") != "success":
            errors = data.get("response", {}).get("errors", data.get("response", {}))
            raise RuntimeError(f"AfroMessage send failed: {errors}")

        msg_id = data.get("response", {}).get("message_id")
        return {"provider": "afromessage", "message_id": msg_id, "raw": data}


class GeezSmsProvider(SmsProvider):
    """Stub for GeezSMS (https://geezsms.com). Fill in endpoint/params when you have an account."""

    async def send(self, phone: str, message: str) -> dict:
        if not settings.SMS_API_KEY or not settings.SMS_API_BASE_URL:
            raise RuntimeError(
                "GeezSMS provider not configured (SMS_API_KEY / SMS_API_BASE_URL)"
            )
        payload = {
            "phone": phone,
            "message": message,
            "sender": settings.SMS_SENDER_ID,
            "token": settings.SMS_API_KEY,
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{settings.SMS_API_BASE_URL}", json=payload, timeout=10
            )
        data = resp.json()
        print(repr(resp.text))
        return {"provider": "geezsms", "message_id": data.get("id"), "raw": data}


_PROVIDERS = {
    "mock": MockSmsProvider,
    "afromessage": AfroMessageProvider,
    "geezsms": GeezSmsProvider,
}


def get_sms_provider() -> SmsProvider:
    name = settings.SMS_PROVIDER.lower()
    cls = _PROVIDERS.get(name)
    if not cls:
        raise ValueError(f"Unknown SMS_PROVIDER: {name}. Valid: {list(_PROVIDERS)}")
    return cls()
