from collections import Counter, defaultdict
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import replies as reply_sync
from app.api.v1.applications import blocked, detail, owned
from app.api.v1.auth import current_user
from app.applications import service
from app.audit import audit
from app.db import get_session
from app.matching.service import load_inputs
from app.models import Application, AuditLog, EmailDraft, FollowUp, Job, JobMatch, Reply

router = APIRouter(tags=["pipeline"])

ACTION_TEXT = {
    "application_created": "Application started", "draft_created": "Email and CV prepared", "draft_edited": "You edited the email", "approved": "You approved the email",
    "test_sent": "Test email sent to yourself", "sent": "Email sent", "send_failed": "Sending failed", "send_unconfirmed": "Sending was not confirmed",
    "reply_detected": "A reply arrived", "bounce_detected": "The email bounced", "followup_drafted": "Follow-up drafted", "followup_sent": "Follow-up sent",
    "marked_responded": "Marked as responded", "marked_interview": "Marked as interview", "marked_offer": "Marked as offer", "marked_rejected": "Marked as rejected",
    "marked_withdrawn": "Marked as withdrawn", "marked_applied_manually": "Marked as applied by hand", "marked_draft": "Moved back to draft",
}


@router.get("/applications/{app_id}/timeline")
async def timeline(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    ev = [{"at": r.created_at.isoformat(), "text": ACTION_TEXT[r.action]} for r in (await session.execute(
        select(AuditLog).where(AuditLog.user_id == user["id"], AuditLog.entity == "application", AuditLog.entity_id == a.id))).scalars() if r.action in ACTION_TEXT]
    for r in (await session.execute(select(Reply).where(Reply.application_id == a.id))).scalars():
        ev.append({"at": r.received_at.isoformat(), "text": {"reply": "Reply received", "auto": "Automatic reply received", "bounce": "Delivery failure notice received"}[r.kind]})
    return sorted(ev, key=lambda e: e["at"], reverse=True)


@router.post("/applications/{app_id}/replies/seen")
async def mark_seen(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    for r in (await session.execute(select(Reply).where(Reply.application_id == a.id, Reply.seen.is_(False)))).scalars():
        r.seen = True
    await session.commit()
    return {"ok": True}


@router.get("/replies/status")
async def replies_status(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    st = await service.send_status(session, user["id"])
    unseen = (await session.execute(select(func.count()).select_from(Reply).join(Application, Application.id == Reply.application_id).where(
        Application.user_id == user["id"], Reply.seen.is_(False), Reply.kind == "reply"))).scalar_one()
    return {"enabled": st["replies_enabled"], "gmail_connected": st["gmail_connected"], "last_checked_at": reply_sync.last_checked(user["id"]), "unseen": unseen}


@router.post("/replies/sync", status_code=202)
async def replies_sync(tasks: BackgroundTasks, user: dict = Depends(current_user)):
    last = reply_sync.last_checked(user["id"])
    if last and (service.utcnow() - service.aware(__import__("datetime").datetime.fromisoformat(last))).total_seconds() < 60:
        return {"throttled": True}
    tasks.add_task(reply_sync.sync_user, user["id"])
    return {"queued": True}


# ---------- follow-ups ----------

@router.post("/applications/{app_id}/follow-up", status_code=202)
async def create_followup(app_id: int, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    state = await service.followup_state(session, a)
    if not state["can_create"]:
        raise HTTPException(409, {"code": "not_allowed", "message": state["reason"]})
    fus = (await session.execute(select(FollowUp).where(FollowUp.application_id == a.id))).scalars().all()
    open_ = next((f for f in fus if not f.sent_at), None)
    if open_ and open_.status != "failed":
        return {"id": open_.id}
    fu = open_ or FollowUp(application_id=a.id, n=sum(1 for f in fus if f.sent_at) + 1)
    fu.status, fu.send_error, fu.approved_hash, fu.approved_at = "writing", None, None, None
    session.add(fu)
    await session.commit()
    tasks.add_task(service.prepare_followup, fu.id)
    return {"id": fu.id}


async def owned_followup(session: AsyncSession, user_id: int, fid: int) -> tuple[FollowUp, Application]:
    fu = await session.get(FollowUp, fid)
    a = await session.get(Application, fu.application_id) if fu else None
    if not fu or not a or a.user_id != user_id:
        raise HTTPException(404, "Follow-up not found")
    return fu, a


class FollowUpIn(BaseModel):
    subject: str = Field(max_length=300)
    body: str = Field(max_length=5000)


@router.put("/followups/{fid}")
async def edit_followup(fid: int, body: FollowUpIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    fu, a = await owned_followup(session, user["id"], fid)
    if fu.sent_at:
        raise HTTPException(409, "This follow-up was already sent")
    if any(c in body.subject for c in "\r\n"):
        raise HTTPException(422, "The subject must be one line")
    fu.subject, fu.body, fu.generated_by, fu.status = body.subject, body.body, "user", "draft"
    fu.approved_hash = fu.approved_at = None
    await session.commit()
    return await detail(session, a)


@router.post("/followups/{fid}/approve")
async def approve_followup(fid: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    fu, a = await owned_followup(session, user["id"], fid)
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
    if fu.sent_at or not d or not d.to_email or not fu.body.strip() or not fu.subject.strip() or fu.status != "draft":
        raise HTTPException(409, {"code": "incomplete", "message": "This follow-up cannot be approved yet."})
    fu.approved_hash, fu.approved_at = service.followup_hash(fu, d.to_email), service.utcnow()
    audit(session, user["id"], "user", "followup_approved", "application", a.id, n=fu.n)
    await session.commit()
    return await detail(session, a)


@router.post("/followups/{fid}/send")
async def send_followup(fid: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    fu, a = await owned_followup(session, user["id"], fid)
    try:
        await service.send_followup(session, a, fu)
    except service.SendBlocked as exc:
        raise blocked(exc)
    return await detail(session, a)


@router.delete("/followups/{fid}")
async def delete_followup(fid: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    fu, a = await owned_followup(session, user["id"], fid)
    if fu.sent_at:
        raise HTTPException(409, "This follow-up was already sent")
    await session.delete(fu)
    await session.commit()
    return await detail(session, a)


# ---------- analytics ----------

SENT_FAMILY = ("sent", "applied_manually", "responded", "interview", "offer", "rejected", "withdrawn")
RESPONDED = ("responded", "interview", "offer", "rejected")


def week_start(d):
    d = d.date() if hasattr(d, "date") else d
    return d - timedelta(days=d.weekday())


@router.get("/analytics/summary")
async def analytics(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    now = service.utcnow()
    live = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None), Job.remote_type == "remote"]
    discovered = (await session.execute(select(func.count()).select_from(Job).where(*live))).scalar_one()
    _, _, h = await load_inputs(session, user["id"])
    matching = (await session.execute(select(func.count()).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(
        *live, JobMatch.user_id == user["id"], JobMatch.profile_hash == (h or "none"), JobMatch.gate_failed.is_(None), JobMatch.score >= 70))).scalar_one()

    rows = (await session.execute(select(Application, Job, EmailDraft).join(Job, Job.id == Application.job_id).outerjoin(
        EmailDraft, EmailDraft.application_id == Application.id).where(Application.user_id == user["id"]))).all()
    prepared = sum(1 for a, _, _ in rows if a.prep_status == "ready")
    sent_rows = [(a, j, d) for a, j, d in rows if a.status in SENT_FAMILY]
    sent_at = lambda a, d: service.aware(d.sent_at) if d and d.sent_at else service.aware(a.updated_at)  # noqa: E731
    responded = [a for a, _, _ in sent_rows if a.status in RESPONDED]
    interviews = [a for a, _, _ in sent_rows if a.status in ("interview", "offer")]
    counts = Counter(a.status for a, _, _ in sent_rows)
    sent_n = len(sent_rows)
    rate = lambda n: round(100 * n / sent_n) if sent_n else None  # noqa: E731

    by_source: dict[str, dict] = defaultdict(lambda: {"sent": 0, "responses": 0})
    tags: Counter = Counter()
    for a, j, _ in sent_rows:
        by_source[j.source]["sent"] += 1
        if a.status in RESPONDED:
            by_source[j.source]["responses"] += 1
            tags.update(t for t in (j.tags or [])[:6])
    from app.sources import adapters
    sources = sorted(({"key": k, "name": adapters.SOURCES[k].name if k in adapters.SOURCES else k, **v, "rate": round(100 * v["responses"] / v["sent"])} for k, v in by_source.items()),
                     key=lambda x: (-x["responses"], -x["sent"]))

    weeks = [week_start(now) - timedelta(weeks=i) for i in range(11, -1, -1)]
    wk_sent, wk_found = Counter(week_start(sent_at(a, d)) for a, _, d in sent_rows), Counter()
    for (fs,) in (await session.execute(select(Job.first_seen_at).where(*live, Job.first_seen_at >= now - timedelta(weeks=12)))).all():
        wk_found[week_start(service.aware(fs))] += 1
    months = [(now.year + (now.month - 1 - i) // 12, (now.month - 1 - i) % 12 + 1) for i in range(5, -1, -1)]
    mo_sent = Counter((sent_at(a, d).year, sent_at(a, d).month) for a, _, d in sent_rows)

    sal: dict[str, list[float]] = defaultdict(list)
    for cur, lo, hi in (await session.execute(select(Job.salary_currency, Job.salary_min, Job.salary_max).where(*live, Job.salary_currency.is_not(None)))).all():
        vals = [v for v in (lo, hi) if v]
        if vals:
            sal[cur].append(sum(vals) / len(vals))
    salaries = sorted(({"currency": c, "average": round(sum(v) / len(v)), "jobs": len(v)} for c, v in sal.items()), key=lambda x: -x["jobs"])

    return {
        "funnel": {"discovered": discovered, "matching": matching, "prepared": prepared, "sent": sent_n, "responded": len(responded),
                   "interviews": len(interviews), "offers": counts.get("offer", 0), "rejected": counts.get("rejected", 0)},
        "response_rate": rate(len(responded)), "interview_rate": rate(len(interviews)),
        "salaries": salaries, "sources": sources, "tags_on_responses": [{"tag": t, "count": n} for t, n in tags.most_common(8)],
        "weekly": [{"label": f"{w:%b %d}", "sent": wk_sent.get(w, 0), "discovered": wk_found.get(w, 0)} for w in weeks],
        "monthly": [{"label": f"{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m - 1]}", "sent": mo_sent.get((y, m), 0)} for y, m in months],
    }
