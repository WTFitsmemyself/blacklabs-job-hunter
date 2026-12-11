import os
import tempfile

os.environ["ALLOW_DEV_LOGIN"] = "true"
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["DATA_DIR"] = tempfile.mkdtemp()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import db
import app.api.v1.profile as profile_api
import app.sync as sync_mod
from app.main import app

db.engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
db.SessionLocal = async_sessionmaker(db.engine, expire_on_commit=False)
profile_api.SessionLocal = db.SessionLocal
sync_mod.SessionLocal = db.SessionLocal


async def _session():
    async with db.SessionLocal() as s:
        yield s

app.dependency_overrides[db.get_session] = _session


@pytest.fixture()
def client():
    with TestClient(app) as c:
        assert c.post("/api/v1/auth/dev-login").status_code == 200
        yield c
