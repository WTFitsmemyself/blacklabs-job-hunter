from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.api.v1 import applications, auth, contacts, gmail, integrations, jobs, matches, overview, pipeline, profile
from app.db import init_db
from app.config import settings

@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_create_tables:  # tests only; real deployments use Alembic
        await init_db()
    yield


app = FastAPI(title="BlackLabs Job Hunter API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=settings.frontend_url.startswith("https"),
    max_age=60 * 60 * 24 * 14,
)


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(auth.router, prefix="/api/v1")
app.include_router(integrations.router, prefix="/api/v1")
app.include_router(overview.router, prefix="/api/v1")
app.include_router(profile.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(matches.router, prefix="/api/v1")
app.include_router(contacts.router, prefix="/api/v1")
app.include_router(applications.router, prefix="/api/v1")
app.include_router(gmail.router, prefix="/api/v1")
app.include_router(pipeline.router, prefix="/api/v1")
