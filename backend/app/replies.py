"""Reply detection from Gmail thread headers. Only the narrow gmail.metadata permission is used: no message bodies are read."""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gmail
from app.audit import audit
from app.db import SessionLocal
from app.models import Application, EmailDraft, GmailConnection, Reply

log = logging.getLogger(__name__)
WATCH = ("sent", "responded", "interview", "offer")
_last_checked: dict[int, str] = {}

OFFER = ("pleased to offer", "offer letter", "we'd like to offer", "we would like to offer", "extend an offer", "extend you an offer")
REJECT = ("unfortunately", "not moving forward", "will not be moving", "other candidates", "decided to pursue", "regret to inform",
          "not be proceeding", "position has been filled", "not selected")
INTERVIEW = ("interview", "schedule a call", "schedule a chat", "book a time", "calendly", "introductory call", "intro call", "speak with you", "your availability")


def suggest(snippet: str) -> str | None:
    """A hint from Gmail's short snippet, shown to you as a question. It never changes a status by itself."""
    t = snippet.lower()
    if any(k in t for k in OFFER):
        return "offer"
    if any(k in t for k in REJECT):
        return "rejection"
    if any(k in t for k in INTERVIEW):
        return "interview"
    return None


def kind_of(h: dict) -> str:
    frm, subj = h.get("from", "").lower(), h.get("subject", "").lower()
    if "mailer-daemon" in frm or "postmaster" in frm or "delivery status notification" in subj or "undeliverable" in subj:
        return "bounce"
    if h.get("auto-submitted", "no").lower() != "no" or h.get("precedence", "").lower() in ("bulk", "auto_reply", "junk") or h.get("x-autoreply"):
        return "auto"
    return "reply"


async def sync_user(user_id: int, session: AsyncSession | None = None) -> dict:
    own = session is None
    session = session or SessionLocal()
    try:
        conn = (await session.execute(select(GmailConnection).where(GmailConnection.user_id == user_id))).scalar_one_or_none()
        if not conn or "replies" not in (conn.scopes or ""):
            return {"skipped": "reply detection is off"}
        rows = (await session.execute(select(Application, EmailDraft).join(EmailDraft, EmailDraft.application_id == Application.id).where(
            Application.user_id == user_id, Application.status.in_(WATCH), EmailDraft.gmail_thread_id.is_not(None)))).all()
        known = {m for (m,) in (await session.execute(select(Reply.gmail_message_id))).all()}
        new = 0
        for app, draft in rows:
            try:
                msgs = await gmail.get_thread(conn.refresh_token_enc, draft.gmail_thread_id)
            except gmail.GmailError as exc:
                _last_checked[user_id] = datetime.now(timezone.utc).isoformat()
                return {"error": str(exc), "new": new}
            for m in msgs:
                h = m["headers"]
                if m["id"] in known or "SENT" in m["labels"] or conn.email.lower() in h.get("from", "").lower() or m["id"] == draft.gmail_message_id:
                    continue
                kind = kind_of(h)
                when = datetime.fromtimestamp(m["internal_ms"] / 1000, tz=timezone.utc)
                snippet = m["snippet"][:300]
                session.add(Reply(application_id=app.id, gmail_message_id=m["id"], from_text=h.get("from", "")[:300], received_at=when, snippet=snippet,
                                  kind=kind, suggestion=suggest(snippet) if kind == "reply" else None))
                known.add(m["id"])
                new += 1
                if kind == "reply" and app.status == "sent":
                    app.status, app.response_at = "responded", when
                    audit(session, user_id, "system", "reply_detected", "application", app.id)
                elif kind == "bounce":
                    draft.send_error = "Delivery failed: the address did not accept the email."
                    audit(session, user_id, "system", "bounce_detected", "application", app.id)
        await session.commit()
        _last_checked[user_id] = datetime.now(timezone.utc).isoformat()
        return {"checked": len(rows), "new": new}
    finally:
        if own:
            await session.close()


async def sync_all_users() -> None:
    async with SessionLocal() as s:
        ids = [uid for (uid,) in (await s.execute(select(GmailConnection.user_id))).all()]
    for uid in ids:
        await sync_user(uid)


def last_checked(user_id: int) -> str | None:
    return _last_checked.get(user_id)
