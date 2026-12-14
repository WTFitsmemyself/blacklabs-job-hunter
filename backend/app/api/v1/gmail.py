from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.audit import audit
from app.config import settings
from app.db import get_session
from app.gmail import SCOPE, SCOPE_WITH_REPLIES
from app.models import GmailConnection
from app.security import encrypt

router = APIRouter(prefix="/gmail", tags=["gmail"])
oauth = OAuth()
if settings.google_client_id:
    oauth.register(name="gmail", client_id=settings.google_client_id, client_secret=settings.google_client_secret,
                   server_metadata_url="https://accounts.google.com/.well-known/openid-configuration", client_kwargs={"scope": SCOPE_WITH_REPLIES})


@router.get("/connect")
async def connect(request: Request, replies: bool = False, user: dict = Depends(current_user)):
    if not hasattr(oauth, "gmail"):
        raise HTTPException(503, "Google OAuth is not configured")
    # Sending only by default. Reply detection (headers only) is a separate, explicit opt-in.
    extra = {"access_type": "offline", "prompt": "consent", "login_hint": user["email"], "scope": SCOPE_WITH_REPLIES if replies else SCOPE}
    if settings.google_workspace_domain:
        extra["hd"] = settings.google_workspace_domain
    return await oauth.gmail.authorize_redirect(request, f"{settings.backend_url}/api/v1/gmail/callback", **extra)


@router.get("/callback")
async def callback(request: Request, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    back = f"{settings.frontend_url}/settings"
    try:
        token = await oauth.gmail.authorize_access_token(request)
    except Exception:  # noqa: BLE001
        return RedirectResponse(f"{back}?gmail=denied")
    refresh = token.get("refresh_token")
    if "gmail.send" not in (token.get("scope") or "") or not refresh:
        return RedirectResponse(f"{back}?gmail=incomplete")
    email = (token.get("userinfo") or {}).get("email") or user["email"]
    scopes = "send,replies" if "gmail.metadata" in (token.get("scope") or "") else "send"
    row = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == user["id"]))).scalar_one_or_none()
    if row:
        row.email, row.refresh_token_enc, row.scopes = email, encrypt(refresh), scopes
    else:
        session.add(GmailConnection(user_id=user["id"], email=email, refresh_token_enc=encrypt(refresh), scopes=scopes))
    audit(session, user["id"], "user", "gmail_connected", "gmail", None, email=email, scopes=scopes)
    await session.commit()
    return RedirectResponse(f"{back}?gmail=connected")


@router.post("/disconnect")
async def disconnect(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    row = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == user["id"]))).scalar_one_or_none()
    if row:
        await session.delete(row)
        audit(session, user["id"], "user", "gmail_disconnected", "gmail", None)
        await session.commit()
    return {"ok": True}
