from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import RedirectResponse

from app.config import settings
from app.db import get_session
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

oauth = OAuth()
if settings.google_client_id:
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        # Gmail send scope is added in milestone M4, not here.
        client_kwargs={"scope": "openid email profile"},
    )


async def upsert_user(session: AsyncSession, email: str | None, name: str | None, picture: str | None, provider: str) -> dict:
    if not email:
        raise HTTPException(400, "The account has no email address")
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, name=name, picture=picture)
        session.add(user)
    else:
        user.name, user.picture = name, picture
    await session.commit()
    return {"id": user.id, "email": user.email, "name": user.name, "picture": user.picture, "provider": provider}


def current_user(request: Request) -> dict:
    user = request.session.get("user")
    if not user or "id" not in user:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


@router.get("/options")
async def options():
    return {
        "google": bool(settings.google_client_id and settings.google_client_secret),
        "dev_login": settings.allow_dev_login,
    }


@router.get("/google/login")
async def google_login(request: Request):
    if not hasattr(oauth, "google"):
        raise HTTPException(503, "Google OAuth is not configured")
    redirect_uri = f"{settings.backend_url}/api/v1/auth/google/callback"
    extra = {"hd": settings.google_workspace_domain} if settings.google_workspace_domain else {}
    return await oauth.google.authorize_redirect(request, redirect_uri, **extra)


@router.get("/google/callback")
async def google_callback(request: Request, session: AsyncSession = Depends(get_session)):
    if not hasattr(oauth, "google"):
        raise HTTPException(503, "Google OAuth is not configured")
    token = await oauth.google.authorize_access_token(request)
    info = token.get("userinfo") or {}
    domain = settings.google_workspace_domain
    if domain and info.get("hd") != domain:
        raise HTTPException(403, "This account is not in the allowed Workspace domain")
    request.session["user"] = await upsert_user(session, info.get("email"), info.get("name"), info.get("picture"), "google")
    return RedirectResponse(settings.frontend_url)


@router.post("/dev-login")
async def dev_login(request: Request, session: AsyncSession = Depends(get_session)):
    if not settings.allow_dev_login:
        raise HTTPException(404)
    request.session["user"] = await upsert_user(session, "dev@localhost", "Local dev user", None, "dev")
    return {"ok": True}


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return user
