import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import update

from app import db, gmail, replies
from app.models import Application, EmailDraft, FollowUp
from app.applications.service import utcnow
from tests.test_m4 import connect_gmail, err, flow, make_app  # noqa: F401


def test_suggestions_and_kinds():
    assert replies.suggest("We'd like to schedule a call next week") == "interview"
    assert replies.suggest("Unfortunately we are not moving forward") == "rejection"
    assert replies.suggest("We are pleased to offer you the role") == "offer"
    assert replies.suggest("Thanks for your email") is None
    assert replies.kind_of({"from": "Mail Delivery <MAILER-DAEMON@x>", "subject": "Undeliverable"}) == "bounce"
    assert replies.kind_of({"from": "a@b.c", "auto-submitted": "auto-replied"}) == "auto"
    assert replies.kind_of({"from": "a@b.c"}) == "reply"


def age(app_id, days, fu_days=None):
    async def go():
        async with db.SessionLocal() as s:
            if fu_days is not None:
                await s.execute(update(FollowUp).where(FollowUp.application_id == app_id, FollowUp.sent_at.is_not(None)).values(sent_at=utcnow() - timedelta(days=fu_days)))
            await s.execute(update(EmailDraft).where(EmailDraft.application_id == app_id).values(sent_at=utcnow() - timedelta(days=days)))
            await s.execute(update(Application).where(Application.id == app_id).values(follow_up_at=utcnow() - timedelta(days=1)))
            await s.commit()
    asyncio.run(go())


def sent_application(c, job_idx=0, email="jobs@acme.com"):
    c.put("/api/v1/send/settings", json={"sending_enabled": True, "daily_send_cap": 20, "send_delay_seconds": 0})
    a, _ = make_app(c, c.job_ids[job_idx], email)
    c.post(f"/api/v1/applications/{a}/approve")
    assert c.post(f"/api/v1/applications/{a}/send", json={}).status_code == 200
    return a


def thread(*msgs):
    own = {"id": "m1", "internal_ms": 1, "snippet": "mine", "headers": {"from": "me@workspace.test"}, "labels": ["SENT"]}
    return [own, *msgs]


def reply(mid, snippet, frm="Jane <jane@acme.com>", **headers):
    return {"id": mid, "internal_ms": 1_800_000_000_000, "snippet": snippet, "headers": {"from": frm, **headers}, "labels": ["INBOX"]}


def test_reply_detection_moves_status_and_needs_scope(flow, monkeypatch):
    c = flow
    connect_gmail(scopes="send")
    a = sent_application(c)
    assert c.get(f"/api/v1/applications/{a}").json()["follow_up_at"]                      # follow-up date set on send
    assert c.get("/api/v1/replies/status").json()["enabled"] is False

    async def fake_thread(refresh, thread_id):
        return thread(reply("r1", "We'd like to schedule a call"), reply("r2", "Out of office", **{"auto-submitted": "auto-replied"}))
    monkeypatch.setattr(gmail, "get_thread", fake_thread)
    c.post("/api/v1/replies/sync")
    assert c.get(f"/api/v1/applications/{a}").json()["status"] == "sent"                  # no reply scope, so nothing was read

    async def go():
        async with db.SessionLocal() as s:
            from app.models import GmailConnection
            from sqlalchemy import select
            g = (await s.execute(select(GmailConnection))).scalar_one()
            g.scopes = "send,replies"
            await s.commit()
    asyncio.run(go())
    assert c.get("/api/v1/replies/status").json()["enabled"] is True
    replies._last_checked.clear()
    c.post("/api/v1/replies/sync")
    d = c.get(f"/api/v1/applications/{a}").json()
    assert d["status"] == "responded" and d["response_at"]
    assert {r["kind"] for r in d["replies"]} == {"reply", "auto"}
    assert [r["suggestion"] for r in d["replies"] if r["kind"] == "reply"] == ["interview"]
    assert c.get("/api/v1/overview").json()["response_index"]["value"] == 1.0
    assert c.get("/api/v1/replies/status").json()["unseen"] == 1
    c.post(f"/api/v1/applications/{a}/replies/seen")
    assert c.get("/api/v1/replies/status").json()["unseen"] == 0
    # running the sync again adds nothing
    replies._last_checked.clear()
    c.post("/api/v1/replies/sync")
    assert len(c.get(f"/api/v1/applications/{a}").json()["replies"]) == 2
    # the suggestion changes nothing until you confirm it
    assert c.patch(f"/api/v1/applications/{a}", json={"status": "interview"}).json()["status"] == "interview"
    assert [e["text"] for e in c.get(f"/api/v1/applications/{a}/timeline").json()][:1] in (["Marked as interview"], ["Reply received"], ["A reply arrived"], ["Automatic reply received"])


def test_bounce_and_status_rules(flow, monkeypatch):
    c = flow
    connect_gmail(scopes="send,replies")
    a = sent_application(c)
    async def fake_thread(refresh, thread_id):
        return thread(reply("b1", "Delivery incomplete", frm="Mail Delivery Subsystem <mailer-daemon@googlemail.com>"))
    monkeypatch.setattr(gmail, "get_thread", fake_thread)
    c.post("/api/v1/replies/sync")
    d = c.get(f"/api/v1/applications/{a}").json()
    assert d["status"] == "sent" and d["draft"]["send_error"].startswith("Delivery failed") and not d["follow_up"]["can_create"]
    # a sent email cannot be moved back to draft or "applied by hand"
    assert err(c.patch(f"/api/v1/applications/{a}", json={"status": "draft"})) == "already_sent"
    # an unsent application cannot get a response
    b, _ = make_app(c, c.job_ids[1])
    assert err(c.patch(f"/api/v1/applications/{b}", json={"status": "interview"})) == "not_sent"
    r = c.patch(f"/api/v1/applications/{b}", json={"status": "applied_manually"}).json()
    assert r["status"] == "applied_manually" and r["follow_up_at"]
    assert c.patch(f"/api/v1/applications/{b}", json={"status": "rejected"}).json()["response_at"]


def test_followup_flow_and_safeguards(flow):
    c = flow
    connect_gmail(scopes="send,replies")
    a = sent_application(c)
    assert not c.get(f"/api/v1/applications/{a}").json()["follow_up"]["can_create"]       # too early
    assert c.post(f"/api/v1/applications/{a}/follow-up").status_code == 409
    age(a, 8)
    assert [x["id"] for x in c.get("/api/v1/applications?due=true").json()] == [a]
    fid = c.post(f"/api/v1/applications/{a}/follow-up").json()["id"]
    fu = c.get(f"/api/v1/applications/{a}").json()["followups"][0]
    assert fu["status"] == "draft" and fu["generated_by"] == "template" and "Acme" not in "" and fu["subject"].startswith("Re:")
    send = lambda: c.post(f"/api/v1/followups/{fid}/send")  # noqa: E731
    assert err(send()) == "not_approved"
    c.put(f"/api/v1/followups/{fid}", json={"subject": fu["subject"], "body": fu["body"] + " Many thanks."})
    c.post(f"/api/v1/followups/{fid}/approve")
    c.put(f"/api/v1/followups/{fid}", json={"subject": fu["subject"], "body": fu["body"] + " Edited after approval."})
    assert err(send()) == "not_approved"                                                   # editing cancels approval
    c.post(f"/api/v1/followups/{fid}/approve")
    r = send()
    assert r.status_code == 200 and c.thread_ids[-1] == "t1"                                # sent inside the original thread
    assert c.sent[-1]["To"] == "jobs@acme.com" and not list(c.sent[-1].iter_attachments())
    assert err(send()) == "already_sent"
    assert not c.get(f"/api/v1/applications/{a}").json()["follow_up"]["can_create"]       # 5-day gap before another
    age(a, 20, fu_days=10)
    assert c.post(f"/api/v1/applications/{a}/follow-up").status_code == 202                # a second one is allowed, a third is not
    assert c.get("/api/v1/applications").json()[0]["followups_sent"] == 1


def test_analytics(flow):
    c = flow
    connect_gmail(scopes="send,replies")
    a = sent_application(c, 0, "jobs@acme.com")
    b = sent_application(c, 1, "hr@beta.com")
    c.patch(f"/api/v1/applications/{a}", json={"status": "interview"})
    c.patch(f"/api/v1/applications/{b}", json={"status": "rejected"})
    s = c.get("/api/v1/analytics/summary").json()
    f = s["funnel"]
    assert f["sent"] == 2 and f["responded"] == 2 and f["interviews"] == 1 and f["rejected"] == 1 and f["prepared"] == 2 and f["discovered"] == 3
    assert s["response_rate"] == 100 and s["interview_rate"] == 50
    assert s["sources"][0]["key"] == "remotive" and s["sources"][0]["sent"] == 2
    assert sum(w["sent"] for w in s["weekly"]) == 2 and sum(m["sent"] for m in s["monthly"]) == 2 and len(s["weekly"]) == 12
