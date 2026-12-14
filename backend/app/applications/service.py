import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gmail
from app.applications import cv, email_gen
from app.audit import audit
from app.config import settings
from app.db import SessionLocal
from app.models import (Application, Contact, EmailDraft, FollowUp, GmailConnection, Job, JobMatch, Preferences, Profile, Resume, TailoredResume)
from app.schemas import PreferencesData

log = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
DUP_DAYS = 30


class SendBlocked(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code, self.message, self.status = code, message, status


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def cv_dir() -> Path:
    d = Path(settings.data_dir) / "cvs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resume_path(key: str) -> Path:
    return Path(settings.data_dir) / "resumes" / key


async def send_prefs(session: AsyncSession, user_id: int) -> PreferencesData:
    p = (await session.execute(select(Preferences).where(Preferences.user_id == user_id))).scalar_one_or_none()
    return PreferencesData.model_validate(p.data if p else {})


async def attachment(session: AsyncSession, app: Application) -> tuple[bytes | None, str, str | None]:
    """Returns (pdf bytes, file name, sha256) for what would be attached right now."""
    profile = (await session.execute(select(Profile).where(Profile.user_id == app.user_id))).scalar_one_or_none()
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", (profile.data.get("full_name") if profile else "") or "CV").strip("_") + "_CV.pdf"
    if app.attach == "tailored":
        t = (await session.execute(select(TailoredResume).where(TailoredResume.application_id == app.id))).scalar_one_or_none()
        if t:
            return (cv_dir() / t.file_key).read_bytes(), name, t.sha256
    r = (await session.execute(select(Resume).where(Resume.user_id == app.user_id, Resume.is_primary))).scalar_one_or_none()
    if r:
        data = resume_path(r.file_key).read_bytes()
        return data, name, hashlib.sha256(data).hexdigest()
    return None, name, None


def draft_hash(d: EmailDraft, attach: str, sha: str | None) -> str:
    return hashlib.sha1("\x1f".join([d.to_email or "", d.subject, d.body, attach, sha or ""]).encode()).hexdigest()


async def prepare(application_id: int) -> None:
    """Background job: tailored CV plus email draft for one application."""
    async with SessionLocal() as session:
        app = await session.get(Application, application_id)
        if not app:
            return
        app.prep_status, app.prep_error = "working", None
        await session.commit()
        try:
            job = await session.get(Job, app.job_id)
            profile = (await session.execute(select(Profile).where(Profile.user_id == app.user_id))).scalar_one_or_none()
            if not profile or not (profile.data.get("skills") or profile.data.get("experience")):
                raise ValueError("Complete your profile first. Applications are built from it.")
            content, changes = await cv.tailor(profile.data, job)
            key = f"{uuid.uuid4().hex}.pdf"
            cv.render_pdf(content, cv_dir() / key)
            sha = hashlib.sha256((cv_dir() / key).read_bytes()).hexdigest()
            old = (await session.execute(select(TailoredResume).where(TailoredResume.application_id == app.id))).scalar_one_or_none()
            if old:
                (cv_dir() / old.file_key).unlink(missing_ok=True)
                old.content, old.changes, old.file_key, old.sha256 = content, changes, key, sha
            else:
                session.add(TailoredResume(application_id=app.id, content=content, changes=changes, file_key=key, sha256=sha))
            contact = await session.get(Contact, app.contact_id) if app.contact_id else None
            m = (await session.execute(select(JobMatch).where(JobMatch.user_id == app.user_id, JobMatch.job_id == job.id))).scalar_one_or_none()
            strengths = [s["point"] for s in ((m.reasons or {}).get("strengths", []) if m else [])]
            prev = [b for (b,) in (await session.execute(select(EmailDraft.body).join(Application, Application.id == EmailDraft.application_id).where(
                Application.user_id == app.user_id, Application.id != app.id, EmailDraft.body != "").order_by(EmailDraft.updated_at.desc()).limit(20))).all()]
            mail, by = await email_gen.generate(profile.data, job, contact.name if contact else None, strengths, content, prev)
            draft = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == app.id))).scalar_one_or_none()
            if draft is None:
                draft = EmailDraft(application_id=app.id)
                session.add(draft)
            if not draft.sent_at:
                draft.to_email = contact.email if contact else None
                draft.subject, draft.body, draft.generated_by = mail["subject"], mail["body"], by
                draft.approved_hash = draft.approved_at = draft.send_error = None
                app.status = "draft"
            app.apply_mode = "email" if contact else "manual"
            app.prep_status = "ready"
            audit(session, app.user_id, "ai" if by == "ai" else "system", "draft_created", "application", app.id, generated_by=by, cv_method=changes["method"])
        except ValueError as exc:
            app.prep_status, app.prep_error = "failed", str(exc)
        except Exception:  # noqa: BLE001
            log.exception("prepare failed")
            app.prep_status, app.prep_error = "failed", "Something went wrong while preparing this application"
        await session.commit()


async def sent_today(session: AsyncSession, user_id: int) -> int:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    first = (await session.execute(select(func.count()).select_from(EmailDraft).join(Application, Application.id == EmailDraft.application_id).where(
        Application.user_id == user_id, EmailDraft.sent_at >= start))).scalar_one()
    more = (await session.execute(select(func.count()).select_from(FollowUp).join(Application, Application.id == FollowUp.application_id).where(
        Application.user_id == user_id, FollowUp.sent_at >= start))).scalar_one()
    return first + more


async def last_sent(session: AsyncSession, user_id: int) -> datetime | None:
    a = aware((await session.execute(select(func.max(EmailDraft.sent_at)).join(Application, Application.id == EmailDraft.application_id).where(
        Application.user_id == user_id))).scalar_one())
    b = aware((await session.execute(select(func.max(FollowUp.sent_at)).join(Application, Application.id == FollowUp.application_id).where(
        Application.user_id == user_id))).scalar_one())
    return max([x for x in (a, b) if x], default=None)


async def send_status(session: AsyncSession, user_id: int) -> dict:
    prefs = await send_prefs(session, user_id)
    g = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == user_id))).scalar_one_or_none()
    n, last = await sent_today(session, user_id), await last_sent(session, user_id)
    nxt = (last + timedelta(seconds=prefs.send_delay_seconds)) if last else None
    return {"enabled": prefs.sending_enabled, "daily_cap": prefs.daily_send_cap, "sent_today": n, "remaining": max(0, prefs.daily_send_cap - n),
            "delay_seconds": prefs.send_delay_seconds, "next_allowed_at": nxt.isoformat() if nxt and nxt > utcnow() else None,
            "gmail_connected": g is not None, "gmail_email": g.email if g else None, "follow_up_days": prefs.follow_up_days,
            "replies_enabled": bool(g and "replies" in (g.scopes or ""))}


async def company_duplicate(session: AsyncSession, app: Application, job: Job) -> bool:
    since = utcnow() - timedelta(days=DUP_DAYS)
    q = select(func.count()).select_from(EmailDraft).join(Application, Application.id == EmailDraft.application_id).join(Job, Job.id == Application.job_id).where(
        Application.user_id == app.user_id, Application.id != app.id, EmailDraft.sent_at >= since, func.lower(Job.company_name) == job.company_name.lower())
    return (await session.execute(q)).scalar_one() > 0


async def send(session: AsyncSession, app: Application, *, test: bool, acknowledge_company: bool = False) -> dict:
    """Runs every safety check, then sends. Raises SendBlocked with a plain message when something is not allowed."""
    draft = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == app.id))).scalar_one_or_none()
    job = await session.get(Job, app.job_id)
    st = await send_status(session, app.user_id)
    conn = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == app.user_id))).scalar_one_or_none()
    if not draft or not draft.body.strip() or not draft.subject.strip():
        raise SendBlocked("no_draft", "There is no email to send yet.")
    if not conn:
        raise SendBlocked("gmail_not_connected", "Connect Gmail in Settings first.")
    to = conn.email if test else (draft.to_email or "")
    if not EMAIL_RE.match(to):
        raise SendBlocked("no_recipient", "Add a valid recipient address first.")
    pdf, pdf_name, sha = await attachment(session, app)
    if not test:
        if not st["enabled"]:
            raise SendBlocked("sending_off", "Sending is switched off. Turn it on in Settings when you are ready.")
        if app.status == "sent" or draft.sent_at:
            raise SendBlocked("already_sent", "This application was already sent.")
        if not draft.approved_hash or draft.approved_hash != draft_hash(draft, app.attach, sha):
            raise SendBlocked("not_approved", "Approve the current version of this email before sending.")
        since = utcnow() - timedelta(days=DUP_DAYS)
        dup = (await session.execute(select(func.count()).select_from(EmailDraft).join(Application, Application.id == EmailDraft.application_id).where(
            Application.user_id == app.user_id, func.lower(EmailDraft.to_email) == to.lower(), EmailDraft.sent_at >= since))).scalar_one()
        if dup:
            raise SendBlocked("duplicate_recipient", f"You already emailed {to} in the last {DUP_DAYS} days.")
        if await company_duplicate(session, app, job) and not acknowledge_company:
            raise SendBlocked("duplicate_company", f"You already applied to {job.company_name} in the last {DUP_DAYS} days. Confirm to send anyway.")
        if st["remaining"] <= 0:
            raise SendBlocked("daily_cap", f"Daily limit of {st['daily_cap']} reached. The count resets at midnight UTC.", 429)
        if st["next_allowed_at"]:
            raise SendBlocked("too_soon", f"Wait until {st['next_allowed_at'][11:19]} UTC before the next send.", 429)
    msg = gmail.build_message(to, ("[Test] " if test else "") + draft.subject, draft.body, pdf, pdf_name)
    try:
        res = await gmail.send_message(conn.refresh_token_enc, msg)
    except gmail.AmbiguousSend as exc:
        draft.send_error = str(exc)
        audit(session, app.user_id, "user", "send_unconfirmed", "application", app.id, test=test)
        await session.commit()
        raise SendBlocked("unconfirmed", str(exc), 502)
    except gmail.GmailError as exc:
        draft.send_error = str(exc)
        audit(session, app.user_id, "user", "send_failed", "application", app.id, test=test, error=str(exc))
        await session.commit()
        raise SendBlocked("send_failed", str(exc), 502)
    if test:
        audit(session, app.user_id, "user", "test_sent", "application", app.id)
    else:
        draft.sent_at, draft.gmail_message_id, draft.gmail_thread_id, draft.send_error = utcnow(), res["id"], res["thread_id"], None
        app.status = "sent"
        app.follow_up_at = draft.sent_at + timedelta(days=(await send_prefs(session, app.user_id)).follow_up_days)
        audit(session, app.user_id, "user", "sent", "application", app.id, to=to, gmail_message_id=res["id"])
    await session.commit()
    return {"sent": not test, "test": test}


FOLLOW_UP_MIN_GAP_DAYS = 5
FOLLOW_UP_MAX = 2
DONE = ("responded", "interview", "offer", "rejected", "withdrawn")


async def followup_state(session: AsyncSession, app: Application) -> dict:
    """Whether a follow-up makes sense now, and why not when it does not."""
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == app.id))).scalar_one_or_none()
    fus = (await session.execute(select(FollowUp).where(FollowUp.application_id == app.id).order_by(FollowUp.n))).scalars().all()
    sent = [f for f in fus if f.sent_at]
    if app.status != "sent" or not d or not d.sent_at:
        return {"can_create": False, "due": False, "reason": "Follow-ups are for emails that were sent and have had no reply." if app.status not in DONE else "This application already has a response."}
    if d.send_error and d.send_error.startswith("Delivery failed"):
        return {"can_create": False, "due": False, "reason": "The email bounced. Fix the address and send again instead."}
    if len(sent) >= FOLLOW_UP_MAX:
        return {"can_create": False, "due": False, "reason": f"You already sent {FOLLOW_UP_MAX} follow-ups."}
    last = max([aware(d.sent_at)] + [aware(f.sent_at) for f in sent])
    ready_at = last + timedelta(days=FOLLOW_UP_MIN_GAP_DAYS)
    if utcnow() < ready_at:
        return {"can_create": False, "due": False, "reason": f"Wait until {ready_at:%b %d} to follow up.", "ready_at": ready_at.isoformat()}
    due = bool(app.follow_up_at and aware(app.follow_up_at) <= utcnow())
    return {"can_create": True, "due": due, "reason": None}


def followup_hash(fu: FollowUp, to: str) -> str:
    return hashlib.sha1("\x1f".join(["followup", to, fu.subject, fu.body]).encode()).hexdigest()


async def prepare_followup(followup_id: int) -> None:
    async with SessionLocal() as session:
        fu = await session.get(FollowUp, followup_id)
        if not fu:
            return
        try:
            app = await session.get(Application, fu.application_id)
            job = await session.get(Job, app.job_id)
            d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == app.id))).scalar_one()
            profile = (await session.execute(select(Profile).where(Profile.user_id == app.user_id))).scalar_one()
            contact = await session.get(Contact, app.contact_id) if app.contact_id else None
            mail, by = await email_gen.generate_followup(profile.data, job, contact.name if contact else None, f"{aware(d.sent_at):%b %d}", fu.n, d.body)
            fu.subject = d.subject if d.subject.lower().startswith("re:") else f"Re: {d.subject}"
            fu.body, fu.generated_by, fu.status = mail["body"], by, "draft"
            audit(session, app.user_id, "ai" if by == "ai" else "system", "followup_drafted", "application", app.id, n=fu.n, generated_by=by)
        except Exception:  # noqa: BLE001
            log.exception("follow-up failed")
            fu.status, fu.send_error = "failed", "Could not write the follow-up. Try again."
        await session.commit()


async def send_followup(session: AsyncSession, app: Application, fu: FollowUp) -> None:
    d = (await session.execute(select(EmailDraft).where(EmailDraft.application_id == app.id))).scalar_one_or_none()
    st = await send_status(session, app.user_id)
    conn = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == app.user_id))).scalar_one_or_none()
    fs = await followup_state(session, app)
    if not conn:
        raise SendBlocked("gmail_not_connected", "Connect Gmail in Settings first.")
    if not st["enabled"]:
        raise SendBlocked("sending_off", "Sending is switched off. Turn it on in Settings when you are ready.")
    if fu.sent_at or fu.status == "sent":
        raise SendBlocked("already_sent", "This follow-up was already sent.")
    if not d or not d.to_email or not fs["can_create"]:
        raise SendBlocked("not_allowed", fs.get("reason") or "A follow-up cannot be sent for this application.")
    if not fu.approved_hash or fu.approved_hash != followup_hash(fu, d.to_email):
        raise SendBlocked("not_approved", "Approve the current version of this follow-up before sending.")
    if st["remaining"] <= 0:
        raise SendBlocked("daily_cap", f"Daily limit of {st['daily_cap']} reached. The count resets at midnight UTC.", 429)
    if st["next_allowed_at"]:
        raise SendBlocked("too_soon", f"Wait until {st['next_allowed_at'][11:19]} UTC before the next send.", 429)
    msg = gmail.build_message(d.to_email, fu.subject, fu.body, None, "")
    try:
        res = await gmail.send_message(conn.refresh_token_enc, msg, thread_id=d.gmail_thread_id)
    except gmail.AmbiguousSend as exc:
        fu.send_error = str(exc)
        audit(session, app.user_id, "user", "followup_unconfirmed", "application", app.id)
        await session.commit()
        raise SendBlocked("unconfirmed", str(exc), 502)
    except gmail.GmailError as exc:
        fu.send_error = str(exc)
        audit(session, app.user_id, "user", "followup_failed", "application", app.id, error=str(exc))
        await session.commit()
        raise SendBlocked("send_failed", str(exc), 502)
    fu.sent_at, fu.gmail_message_id, fu.status, fu.send_error = utcnow(), res["id"], "sent", None
    app.follow_up_at = None
    audit(session, app.user_id, "user", "followup_sent", "application", app.id, n=fu.n, to=d.to_email)
    await session.commit()
