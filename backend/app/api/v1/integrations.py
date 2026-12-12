"""Honest integration status: connected, disconnected (not configured) or unavailable (not built or unreachable)."""
import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.v1.auth import current_user
from app.api.v1.jobs import source_statuses
from app.db import get_session
from app.config import settings

router = APIRouter(prefix="/integrations", tags=["integrations"])

def item(key: str, name: str, group: str, status: str, detail: str) -> dict:
    return {"key": key, "name": name, "group": group, "status": status, "detail": detail}


async def check_db() -> dict:
    try:
        engine = create_async_engine(settings.database_url)
        async with engine.connect() as conn:
            await conn.execute(text("select 1"))
        await engine.dispose()
        return item("postgres", "PostgreSQL", "infrastructure", "connected", "Query succeeded")
    except Exception as exc:  # noqa: BLE001
        return item("postgres", "PostgreSQL", "infrastructure", "unavailable", f"{type(exc).__name__}")


async def check_redis() -> dict:
    try:
        client = aioredis.from_url(settings.redis_url)
        await client.ping()
        await client.aclose()
        return item("redis", "Redis", "infrastructure", "connected", "Ping succeeded")
    except Exception as exc:  # noqa: BLE001
        return item("redis", "Redis", "infrastructure", "unavailable", f"{type(exc).__name__}")


async def check_llm() -> dict:
    if not settings.freellmapi_base_url or not settings.freellmapi_key:
        return item("llm", "FreeLLMAPI gateway", "ai", "disconnected", "Set FREELLMAPI_BASE_URL and FREELLMAPI_KEY")
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(
                f"{settings.freellmapi_base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {settings.freellmapi_key}"},
            )
        if r.status_code == 200:
            return item("llm", "FreeLLMAPI gateway", "ai", "connected", "Model list returned")
        return item("llm", "FreeLLMAPI gateway", "ai", "unavailable", f"Gateway answered {r.status_code}")
    except Exception as exc:  # noqa: BLE001
        return item("llm", "FreeLLMAPI gateway", "ai", "unavailable", f"{type(exc).__name__}")


@router.get("/status")
async def status(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    google_ok = bool(settings.google_client_id and settings.google_client_secret)
    from sqlalchemy import select
    from app.models import GmailConnection
    conn = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == user["id"]))).scalar_one_or_none()
    gmail_item = item("gmail_send", "Gmail sending", "accounts", "connected" if conn else "disconnected",
                      f"Connected as {conn.email}" if conn else "Connect Gmail to send applications")
    items = [
        await check_db(),
        await check_redis(),
        await check_llm(),
        item("google_oauth", "Google sign-in", "accounts", "connected" if google_ok else "disconnected",
             "Client configured" if google_ok else "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET"),
        gmail_item,
    ]
    items += [item(x["key"], x["name"], "job sources", x["status"], x["detail"]) for x in await source_statuses(session)]
    return {"items": items}
