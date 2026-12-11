import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.main import app

CV = Path(os.environ.get("TEST_CV", "/mnt/user-data/uploads/cv.pdf"))

FAKE = {"full_name": "Hossein Nouri", "headline": "Senior Product Designer", "skills": [{"name": "Figma", "kind": "tool"}],
        "experience": [{"title": "Senior Product Designer", "company": "TOSAN TECHNO", "start": "Feb 2025", "end": "Present", "bullets": ["x"]}],
        "extra_field_the_model_made_up": 1}


@pytest.fixture()
def client(monkeypatch):
    async def fake(messages, attempts=3):
        return FAKE
    monkeypatch.setattr(llm, "chat_json", fake)
    with TestClient(app) as c:
        assert c.post("/api/v1/auth/dev-login").status_code == 200
        yield c


@pytest.mark.skipif(not CV.exists(), reason="no cv.pdf")
def test_upload_parse_edit(client):
    r = client.post("/api/v1/resumes", files={"file": ("cv.pdf", CV.read_bytes(), "application/pdf")})
    assert r.status_code == 201 and r.json()["is_primary"]
    rid = r.json()["id"]
    got = client.get(f"/api/v1/resumes/{rid}").json()
    assert got["status"] == "parsed", got
    prof = client.get("/api/v1/profile").json()
    assert prof["exists"] and prof["data"]["email"] == "itshosyn@gmail.com"
    assert prof["data"]["linkedin_url"].startswith("https://linkedin.com")
    assert len(prof["data"]["portfolio"]) == 11
    assert prof["data"]["experience"][0]["company"] == "TOSAN TECHNO"
    # duplicate upload is refused
    assert client.post("/api/v1/resumes", files={"file": ("cv.pdf", CV.read_bytes(), "application/pdf")}).status_code == 409
    # edits persist
    data = prof["data"]; data["headline"] = "Edited"
    assert client.put("/api/v1/profile", json=data).json()["data"]["headline"] == "Edited"
    assert client.get("/api/v1/profile").json()["data"]["headline"] == "Edited"
    # preferences round trip
    p = {"titles": ["Senior Product Designer"], "salary_min": 90000, "remote_scopes": ["Remote Europe"]}
    assert client.put("/api/v1/preferences", json=p).json()["salary_min"] == 90000
    assert client.get("/api/v1/resumes/999").status_code == 404


def test_rejects_non_pdf(client):
    r = client.post("/api/v1/resumes", files={"file": ("a.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 415


def test_llm_down_marks_failed(monkeypatch):
    async def down(messages, attempts=3):
        raise llm.LLMUnavailable("The FreeLLMAPI gateway is not reachable")
    monkeypatch.setattr(llm, "chat_json", down)
    with TestClient(app) as c:
        c.post("/api/v1/auth/dev-login")
        if not CV.exists():
            pytest.skip("no cv.pdf")
        r = c.post("/api/v1/resumes", files={"file": ("cv2.pdf", CV.read_bytes() + b"\n%x", "application/pdf")})
        got = c.get(f"/api/v1/resumes/{r.json()['id']}").json()
        assert got["status"] == "failed" and "not reachable" in got["error"]
