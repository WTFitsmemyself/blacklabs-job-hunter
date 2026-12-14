import os
import tempfile

os.environ["ALLOW_DEV_LOGIN"] = "true"
os.environ["AI_MATCHING_ENABLED"] = "false"
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["DATA_DIR"] = tempfile.mkdtemp()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import db, llm
import app.api.v1.profile as profile_api
import app.sync as sync_mod
import app.matching.service as match_service
from app.main import app

db.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
db.SessionLocal = async_sessionmaker(db.engine, expire_on_commit=False)
profile_api.SessionLocal = db.SessionLocal
sync_mod.SessionLocal = db.SessionLocal
match_service.SessionLocal = db.SessionLocal
import app.applications.service as app_service
import app.replies as reply_mod
reply_mod.SessionLocal = db.SessionLocal
app_service.SessionLocal = db.SessionLocal


async def _session():
    async with db.SessionLocal() as s:
        yield s

app.dependency_overrides[db.get_session] = _session


llm.BACKOFF = 0


@pytest.fixture(autouse=True)
def fresh_db():
    import asyncio

    from app import models  # noqa: F401

    async def reset():
        async with db.engine.begin() as conn:
            await conn.run_sync(db.Base.metadata.drop_all)
            await conn.run_sync(db.Base.metadata.create_all)
    asyncio.run(reset())
    reply_mod._last_checked.clear()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        assert c.post("/api/v1/auth/dev-login").status_code == 200
        yield c
