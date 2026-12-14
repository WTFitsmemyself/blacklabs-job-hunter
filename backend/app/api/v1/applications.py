from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.applications import service
from app.audit import audit
from app.db import get_session
from app.models import Application, AuditLog, Contact, EmailDraft, FollowUp, Job, JobMatch, Preferences, Reply, TailoredResume
from app.schemas import PreferencesData

router = APIRouter(tags=["applications"])


async def owned(session: AsyncSession, user_id: int, app_id: int) -> Application:
    a = await session.get(Application, app_id)
    if not a or a.user_id != user_id:
        raise HTTPException(404, "Application not found")
    return a


def blocked(exc: service.SendBlocked):
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message})


async def detail(session: AsyncSession, a: Application) -> dict:
    from app.api.v1.contacts import contact_out
    from app.sources import adapters

    job = await session.get(Job, a.job_id)
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
    t = (await session.execute(select(TailoredResume).where(TailoredResume.application_id == a.id))).scalar_one_or_none()
    contacts = (await session.execute(select(Contact).where(Contact.user_id == a.user_id, Contact.job_id == a.job_id))).scalars().all()
    _, _, sha = await service.attachment(session, a)
    warnings = []
    if a.prep_status == "ready" and not any(c.id == a.contact_id for c in contacts):
        warnings.append("No recruiter address is chosen. Apply on the original posting. Your CV and message are ready to copy.")
    if d and not d.sent_at and await service.company_duplicate(session, a, job):
        warnings.append(f"You already applied to {job.company_name} in the last {service.DUP_DAYS} days.")
    if d and d.generated_by == "template":
        warnings.append("The AI was not available, so this is a plain template. Edit it or regenerate when the gateway is back.")
    sd = adapters.SOURCES.get(job.source)
    replies = (await session.execute(select(Reply).where(Reply.application_id == a.id).order_by(Reply.received_at.desc()))).scalars().all()
    fus = (await session.execute(select(FollowUp).where(FollowUp.application_id == a.id).order_by(FollowUp.n))).scalars().all()
    fstate = await service.followup_state(session, a)
    return {
        "response_at": a.response_at.isoformat() if a.response_at else None, "follow_up_at": a.follow_up_at.isoformat() if a.follow_up_at else None,
        "replies": [{"id": r.id, "from": r.from_text, "at": r.received_at.isoformat(), "snippet": r.snippet, "kind": r.kind, "suggestion": r.suggestion, "seen": r.seen} for r in replies],
        "followups": [{"id": f.id, "n": f.n, "status": f.status, "subject": f.subject, "body": f.body, "generated_by": f.generated_by,
                       "approved": bool(f.approved_hash and d and d.to_email and f.approved_hash == service.followup_hash(f, d.to_email)),
                       "sent_at": f.sent_at.isoformat() if f.sent_at else None, "send_error": f.send_error} for f in fus],
        "follow_up": fstate,
        "id": a.id, "status": a.status, "apply_mode": a.apply_mode, "prep_status": a.prep_status, "prep_error": a.prep_error, "attach": a.attach,
        "notes": a.notes, "contact_id": a.contact_id, "contacts": [contact_out(c) for c in contacts],
        "job": {"id": job.id, "title": job.title, "company_name": job.company_name, "url": job.url, "apply_url": job.apply_url or job.url,
                "source_name": sd.name if sd else job.source},
        "draft": None if not d else {
            "to_email": d.to_email, "subject": d.subject, "body": d.body, "generated_by": d.generated_by, "sent_at": d.sent_at.isoformat() if d.sent_at else None,
            "approved": bool(d.approved_hash and d.approved_hash == service.draft_hash(d, a.attach, sha)),
            "approval_outdated": bool(d.approved_hash and d.approved_hash != service.draft_hash(d, a.attach, sha)), "send_error": d.send_error},
        "cv": None if not t else {"changes": t.changes},
        "warnings": warnings, "send": await service.send_status(session, a.user_id),
    }


class CreateIn(BaseModel):
    job_id: int
    contact_id: int | None = None


@router.post("/applications", status_code=201)
async def create_application(body: CreateIn, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if not await session.get(Job, body.job_id):
        raise HTTPException(404, "Job not found")
    if body.contact_id:
        c = await session.get(Contact, body.contact_id)
        if not c or c.user_id != user["id"] or c.job_id != body.job_id:
            raise HTTPException(422, "That contact does not belong to this job")
    a = (await session.execute(select(Application).where(Application.user_id == user["id"], Application.job_id == body.job_id))).scalar_one_or_none()
    if a is None:
        a = Application(user_id=user["id"], job_id=body.job_id, contact_id=body.contact_id, apply_mode="email" if body.contact_id else "manual")
        session.add(a)
        await session.flush()
        audit(session, user["id"], "user", "application_created", "application", a.id, job_id=body.job_id)
        await session.commit()
        tasks.add_task(service.prepare, a.id)
    return {"id": a.id}


@router.get("/applications")
async def list_applications(status: str | None = None, due: bool = False, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    q = select(Application, Job, EmailDraft).join(Job, Job.id == Application.job_id).outerjoin(EmailDraft, EmailDraft.application_id == Application.id).where(
        Application.user_id == user["id"]).order_by(Application.updated_at.desc())
    if status:
        q = q.where(Application.status.in_(status.split(",")))
    rows = (await session.execute(q)).all()
    unseen = dict((await session.execute(select(Reply.application_id, func.count()).where(Reply.seen.is_(False), Reply.kind == "reply").group_by(Reply.application_id))).all())
    sent_fu = dict((await session.execute(select(FollowUp.application_id, func.count()).where(FollowUp.sent_at.is_not(None)).group_by(FollowUp.application_id))).all())
    scores = dict((await session.execute(select(JobMatch.job_id, JobMatch.score).where(JobMatch.user_id == user["id"], JobMatch.gate_failed.is_(None)))).all())
    now = service.utcnow()
    out = []
    for a, j, d in rows:
        is_due = bool(a.status == "sent" and a.follow_up_at and service.aware(a.follow_up_at) <= now and sent_fu.get(a.id, 0) < service.FOLLOW_UP_MAX
                      and not (d and d.send_error and d.send_error.startswith("Delivery failed")))
        if due and not is_due:
            continue
        out.append({"id": a.id, "status": a.status, "prep_status": a.prep_status, "apply_mode": a.apply_mode, "job_id": j.id, "job_title": j.title, "company_name": j.company_name,
                    "to_email": d.to_email if d else None, "sent_at": d.sent_at.isoformat() if d and d.sent_at else None, "match": scores.get(j.id),
                    "follow_up_at": a.follow_up_at.isoformat() if a.follow_up_at else None, "follow_up_due": is_due, "unseen_replies": unseen.get(a.id, 0),
                    "followups_sent": sent_fu.get(a.id, 0), "bounced": bool(d and d.send_error and d.send_error.startswith("Delivery failed")),
                    "updated_at": a.updated_at.isoformat() if a.updated_at else None})
    return out


@router.get("/applications/{app_id}")
async def get_application(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await detail(session, await owned(session, user["id"], app_id))


class DraftIn(BaseModel):
    to_email: str | None = None
    subject: str = Field(max_length=300)
    body: str = Field(max_length=10000)


@router.put("/applications/{app_id}/draft")
async def edit_draft(app_id: int, body: DraftIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
    if d is None:
        d = EmailDraft(application_id=a.id)
        session.add(d)
    if d.sent_at:
        raise HTTPException(409, "This email was already sent")
    to = (body.to_email or "").strip() or None
    if to and not service.EMAIL_RE.match(to):
        raise HTTPException(422, "That is not a valid email address")
    if any(ch in body.subject for ch in "\r\n"):
        raise HTTPException(422, "The subject must be one line")
    d.to_email, d.subject, d.body, d.generated_by = to, body.subject, body.body, "user"
    d.approved_hash = d.approved_at = None
    a.status = "draft"
    a.apply_mode = "email" if to else "manual"
    audit(session, user["id"], "user", "draft_edited", "application", a.id)
    await session.commit()
    return await detail(session, a)


class PatchIn(BaseModel):
    notes: str | None = None
    attach: Literal["tailored", "master"] | None = None
    contact_id: int | None = None
    status: Literal["draft", "applied_manually", "responded", "interview", "offer", "rejected", "withdrawn"] | None = None
    follow_up_at: datetime | None = None


@router.patch("/applications/{app_id}")
async def patch_application(app_id: int, body: PatchIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    fields = body.model_fields_set
    if "notes" in fields:
        a.notes = body.notes
    if "follow_up_at" in fields:
        a.follow_up_at = body.follow_up_at
    if "attach" in fields and body.attach and body.attach != a.attach:
        a.attach = body.attach  # changing the attachment changes the approval hash, so a previous approval stops counting
    if "contact_id" in fields:
        c = await session.get(Contact, body.contact_id) if body.contact_id else None
        if body.contact_id and (not c or c.user_id != user["id"] or c.job_id != a.job_id):
            raise HTTPException(422, "That contact does not belong to this job")
        a.contact_id = body.contact_id
        d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
        if d and not d.sent_at:
            d.to_email = c.email if c else None
            d.approved_hash = d.approved_at = None
        a.apply_mode = "email" if c else "manual"
    if "status" in fields and body.status:
        d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
        was_sent = bool(d and d.sent_at)
        outcome = body.status in ("responded", "interview", "offer", "rejected", "withdrawn")
        if body.status in ("draft", "applied_manually") and was_sent:
            raise HTTPException(409, {"code": "already_sent", "message": "This application was already sent by email."})
        if outcome and not (was_sent or a.status in ("applied_manually", "responded", "interview", "offer", "rejected", "withdrawn")):
            raise HTTPException(409, {"code": "not_sent", "message": "Only an application that was sent can get a response."})
        a.status = body.status
        if body.status in ("responded", "interview", "offer", "rejected") and not a.response_at:
            a.response_at = service.utcnow()
        if body.status == "applied_manually":
            a.follow_up_at = service.utcnow() + timedelta(days=(await service.send_prefs(session, user["id"])).follow_up_days)
        audit(session, user["id"], "user", f"marked_{body.status}", "application", a.id)
    await session.commit()
    return await detail(session, a)


@router.post("/applications/{app_id}/regenerate", status_code=202)
async def regenerate(app_id: int, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    if a.status == "sent":
        raise HTTPException(409, "This email was already sent")
    a.prep_status = "pending"
    await session.commit()
    tasks.add_task(service.prepare, a.id)
    return {"queued": True}


@router.get("/applications/{app_id}/cv.pdf")
async def download_cv(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    t = (await session.execute(select(TailoredResume).where(TailoredResume.application_id == a.id))).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "No tailored CV yet")
    return FileResponse(service.cv_dir() / t.file_key, media_type="application/pdf", filename="tailored_cv.pdf")


@router.post("/applications/{app_id}/approve")
async def approve(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == a.id))).scalar_one_or_none()
    if not d or not d.body.strip() or not d.subject.strip() or not (d.to_email and service.EMAIL_RE.match(d.to_email)):
        raise HTTPException(409, {"code": "incomplete", "message": "Add a recipient, subject and message before approving."})
    if d.sent_at:
        raise HTTPException(409, {"code": "already_sent", "message": "This email was already sent."})
    _, _, sha = await service.attachment(session, a)
    d.approved_hash, d.approved_at = service.draft_hash(d, a.attach, sha), service.utcnow()
    a.status = "approved"
    audit(session, user["id"], "user", "approved", "application", a.id)
    await session.commit()
    return await detail(session, a)


class SendIn(BaseModel):
    acknowledge_company_duplicate: bool = False


@router.post("/applications/{app_id}/send")
async def send_application(app_id: int, body: SendIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    try:
        await service.send(session, a, test=False, acknowledge_company=body.acknowledge_company_duplicate)
    except service.SendBlocked as exc:
        raise blocked(exc)
    return await detail(session, a)


@router.post("/applications/{app_id}/send-test")
async def send_test(app_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    a = await owned(session, user["id"], app_id)
    try:
        await service.send(session, a, test=True)
    except service.SendBlocked as exc:
        raise blocked(exc)
    return {"sent_to_yourself": True}


@router.get("/send/status")
async def send_status(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await service.send_status(session, user["id"])


class SendSettings(BaseModel):
    sending_enabled: bool
    daily_send_cap: int = Field(ge=1, le=50)
    send_delay_seconds: int = Field(ge=0, le=3600)
    follow_up_days: int = Field(default=7, ge=1, le=60)


@router.put("/send/settings")
async def save_send_settings(body: SendSettings, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    p = (await session.execute(select(Preferences).where(Preferences.user_id == user["id"]))).scalar_one_or_none()
    data = PreferencesData.model_validate(p.data if p else {}).model_dump()
    data.update(body.model_dump())
    if p is None:
        session.add(Preferences(user_id=user["id"], data=data))
    else:
        p.data = data
    audit(session, user["id"], "user", "send_settings_changed", "settings", None, **body.model_dump())
    await session.commit()
    return await service.send_status(session, user["id"])


@router.get("/audit")
async def audit_log(limit: int = Query(50, ge=1, le=200), user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(AuditLog).where(AuditLog.user_id == user["id"]).order_by(AuditLog.id.desc()).limit(limit))).scalars()
    return [{"id": r.id, "actor": r.actor, "action": r.action, "entity": r.entity, "entity_id": r.entity_id, "payload": r.payload,
             "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]
