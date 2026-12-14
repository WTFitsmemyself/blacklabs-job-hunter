import asyncio
from pathlib import Path

import fitz
import pytest

from app import db, gmail
from app.applications import cv, email_gen
from app.contacts import discover as disc
from app.models import GmailConnection
from app.security import encrypt
from app.sources import adapters
from app.sources.normalize import NormalizedJob
from tests.test_m3 import GOOD_DESC, PREFS, PROFILE


def test_email_extraction_filters_junk():
    text = "Send your CV to Jobs@Acme.com or ask press@acme.com, noreply@acme.com, jane.doe@acme.com. Logo logo@2x.png"
    got = disc.clean_emails(text)
    assert got == ["jobs@acme.com", "jane.doe@acme.com"]
    assert disc.kind_of("jobs@acme.com") == "careers" and disc.kind_of("jane.doe@acme.com") == "person"


@pytest.mark.asyncio
async def test_private_addresses_are_blocked():
    assert not await disc.host_is_public("localhost")
    assert not await disc.host_is_public("127.0.0.1")
    assert not await disc.host_is_public("169.254.169.254")
    assert not await disc.host_is_public("10.0.0.5")


@pytest.mark.asyncio
async def test_discover_skips_aggregator_and_unreachable_domains(monkeypatch):
    async def mx(domain):
        return "no_mail_server" if domain == "dead.example" else "published"
    monkeypatch.setattr(disc, "mx_status", mx)
    job = type("J", (), {"description": "Mail careers@acme.com, help@remotive.com or x@dead.example", "url": "https://remotive.com/j/1", "apply_url": "https://remotive.com/j/1"})()
    out = await disc.discover(job, "remotive.com")
    assert [o["email"] for o in out] == ["careers@acme.com"] and out[0]["source_url"] == "https://remotive.com/j/1" and out[0]["source_type"] == "posting"


def test_tailoring_never_adds_content(tmp_path):
    raw = {"skills_first": ["Figma", "Kubernetes", "figma", "KYC and onboarding"],
           "experience": [{"index": 0, "bullets": [0, 0, 7, -1]}, {"index": 9, "bullets": [0]}],
           "summary": "Grew revenue 400% at Google."}
    sel = cv.validate_selection(raw, PROFILE)
    assert sel["skills_first"] == ["Figma", "KYC and onboarding"]          # unknown skill dropped, duplicates removed
    assert sel["experience"][0]["bullets"] == [0]                           # bad indexes dropped
    assert sel["summary"] == ""                                             # invented number, so the original summary is kept
    content, changes = cv.build_content(PROFILE, sel)
    assert set(content["skills"]) == {s["name"] for s in PROFILE["skills"]} and content["skills"][0] == "Figma"
    out = tmp_path / "cv.pdf"
    cv.render_pdf(content, out)
    text = "".join(p.get_text() for p in fitz.open(out))
    assert "Test" in text and "EXPERIENCE" in text and "Built KYC flows" in text and "Kubernetes" not in text


def test_email_checks_catch_problems():
    job = type("J", (), {"company_name": "Acme", "title": "Senior Product Designer", "description": "5 years"})()
    ok = {"subject": "Senior Product Designer at Acme", "body": "Hello,\n\nI would love to join Acme. My CV is attached. 5 years in fintech.\n\nTest"}
    assert email_gen.problems(ok, PROFILE, job, "") == []
    bad = {"subject": "Hi", "body": "Hello, I grew sales 300%. Regards"}
    p = email_gen.problems(bad, PROFILE, job, "")
    assert "does not name the company" in p and "does not say the CV is attached" in p and any("number" in x for x in p)
    assert email_gen.similarity("a b c d e f", "a b c d e f") == 1.0


# ---------- full flow ----------

def connect_gmail(user_id=1, scopes="send"):
    async def go():
        async with db.SessionLocal() as s:
            s.add(GmailConnection(user_id=user_id, email="me@workspace.test", refresh_token_enc=encrypt("refresh"), scopes=scopes))
            await s.commit()
    asyncio.run(go())


@pytest.fixture()
def flow(client, monkeypatch):
    jobs = [NormalizedJob(source="remotive", external_id=f"j{i}", title="Senior Product Designer", company_name=f"Co{i}", url=f"https://x/{i}",
                          description=GOOD_DESC, location_raw="Worldwide", remote_type="remote", remote_regions=["Worldwide"], seniority="Senior") for i in range(3)]

    async def fake(c):
        return jobs
    object.__setattr__(adapters.SOURCES["remotive"], "fetch", fake)
    client.put("/api/v1/profile", json=PROFILE)
    client.put("/api/v1/preferences", json=PREFS)
    client.post("/api/v1/sources/remotive/sync")
    sent = []

    async def fake_send(refresh, msg, thread_id=None):
        sent.append(msg)
        client.thread_ids.append(thread_id)
        return {"id": f"m{len(sent)}", "thread_id": f"t{len(sent)}"}
    monkeypatch.setattr(gmail, "send_message", fake_send)
    client.sent = sent
    client.thread_ids = []
    ids = [j["id"] for j in client.get("/api/v1/jobs?sort=newest").json()["items"]]
    client.job_ids = ids
    return client


def make_app(c, job_id, email=None):
    cid = None
    if email:
        cid = c.post(f"/api/v1/jobs/{job_id}/contacts", json={"email": email, "name": "Jane"}).json()["id"]
    a = c.post("/api/v1/applications", json={"job_id": job_id, "contact_id": cid}).json()["id"]
    return a, c.get(f"/api/v1/applications/{a}").json()


def err(r):
    return r.json()["detail"]["code"]


def test_prepare_builds_cv_and_honest_template(flow):
    c = flow
    a, d = make_app(c, c.job_ids[0], "jobs@acme.com")
    assert d["prep_status"] == "ready" and d["apply_mode"] == "email"
    assert d["draft"]["generated_by"] == "template" and d["draft"]["to_email"] == "jobs@acme.com"
    assert any("plain template" in w for w in d["warnings"])
    assert d["cv"]["changes"]["method"] == "rules"
    pdf = c.get(f"/api/v1/applications/{a}/cv.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    _, manual = make_app(c, c.job_ids[1])
    assert manual["apply_mode"] == "manual" and any("No recruiter address" in w for w in manual["warnings"])


def test_send_safeguards(flow):
    c = flow
    connect_gmail()
    a, _ = make_app(c, c.job_ids[0], "jobs@acme.com")
    send = lambda aid, **kw: c.post(f"/api/v1/applications/{aid}/send", json=kw)  # noqa: E731

    assert err(send(a)) == "sending_off"
    c.put("/api/v1/send/settings", json={"sending_enabled": True, "daily_send_cap": 2, "send_delay_seconds": 0})
    assert err(send(a)) == "not_approved"
    assert c.post(f"/api/v1/applications/{a}/approve").json()["draft"]["approved"]
    # any edit after approval cancels it
    d = c.get(f"/api/v1/applications/{a}").json()["draft"]
    r = c.put(f"/api/v1/applications/{a}/draft", json={"to_email": d["to_email"], "subject": d["subject"], "body": d["body"] + " P.S."})
    assert r.json()["draft"]["approved"] is False
    assert err(send(a)) == "not_approved"
    c.post(f"/api/v1/applications/{a}/approve")
    # changing the attachment also cancels approval
    assert c.patch(f"/api/v1/applications/{a}", json={"attach": "master"}).json()["draft"]["approved"] is False
    c.patch(f"/api/v1/applications/{a}", json={"attach": "tailored"})
    c.post(f"/api/v1/applications/{a}/approve")

    test = c.post(f"/api/v1/applications/{a}/send-test")
    assert test.status_code == 200 and c.sent[-1]["To"] == "me@workspace.test" and c.sent[-1]["Subject"].startswith("[Test]")
    assert c.get(f"/api/v1/applications/{a}").json()["status"] == "approved"      # a test never marks it sent
    r = send(a)
    assert r.status_code == 200 and r.json()["status"] == "sent" and c.sent[-1]["To"] == "jobs@acme.com"
    assert any(p.get_content_type() == "application/pdf" for p in c.sent[-1].iter_attachments())
    assert err(send(a)) == "already_sent"

    # same recipient again within 30 days is blocked, different job or not
    b, _ = make_app(c, c.job_ids[1], "jobs@acme.com")
    c.post(f"/api/v1/applications/{b}/approve")
    assert err(send(b)) == "duplicate_recipient"
    # daily cap
    e, _ = make_app(c, c.job_ids[2], "hr@other.com")
    c.post(f"/api/v1/applications/{e}/approve")
    c.put("/api/v1/send/settings", json={"sending_enabled": True, "daily_send_cap": 1, "send_delay_seconds": 0})
    assert err(send(e)) == "daily_cap"
    c.put("/api/v1/send/settings", json={"sending_enabled": True, "daily_send_cap": 5, "send_delay_seconds": 3600})
    assert err(send(e)) == "too_soon"
    audit = [x["action"] for x in c.get("/api/v1/audit").json()]
    assert {"approved", "sent", "draft_edited", "application_created"} <= set(audit)


def test_unconfirmed_send_is_not_marked_sent(flow, monkeypatch):
    c = flow
    connect_gmail()
    a, _ = make_app(c, c.job_ids[0], "jobs@acme.com")
    c.put("/api/v1/send/settings", json={"sending_enabled": True, "daily_send_cap": 5, "send_delay_seconds": 0})
    c.post(f"/api/v1/applications/{a}/approve")

    async def boom(refresh, msg, thread_id=None):
        raise gmail.AmbiguousSend("No answer from Gmail. Check your Sent folder before trying again.")
    monkeypatch.setattr(gmail, "send_message", boom)
    r = c.post(f"/api/v1/applications/{a}/send", json={})
    assert r.status_code == 502 and err(r) == "unconfirmed"
    got = c.get(f"/api/v1/applications/{a}").json()
    assert got["status"] == "approved" and got["draft"]["sent_at"] is None and "Sent folder" in got["draft"]["send_error"]


def test_header_injection_blocked():
    with pytest.raises(gmail.GmailError):
        gmail.build_message("a@b.com", "Hi\r\nBcc: x@y.com", "body", None, "cv.pdf")
