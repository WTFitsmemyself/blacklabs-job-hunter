"""Gmail sending through the official API with the narrow gmail.send scope. Tokens are stored encrypted."""
import base64
import re
from email.message import EmailMessage

import httpx

from app.config import settings
from app.security import decrypt

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE_SEND = "https://www.googleapis.com/auth/gmail.send"
SCOPE_META = "https://www.googleapis.com/auth/gmail.metadata"  # headers and labels only, never message bodies
SCOPE = f"openid email {SCOPE_SEND}"
SCOPE_WITH_REPLIES = f"{SCOPE} {SCOPE_META}"
THREAD_URL = "https://gmail.googleapis.com/gmail/v1/users/me/threads/{}"


class GmailError(Exception):
    pass


class AmbiguousSend(GmailError):
    """The request may or may not have reached Gmail. Never retried automatically."""


async def access_token(refresh_token_enc: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(TOKEN_URL, data={"client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
                                              "refresh_token": decrypt(refresh_token_enc), "grant_type": "refresh_token"})
    except httpx.HTTPError as exc:
        raise GmailError("Could not reach Google to refresh access") from exc
    if r.status_code != 200:
        raise GmailError("Google refused the saved access. Reconnect Gmail in Settings.")
    return r.json()["access_token"]


def build_message(to: str, subject: str, body: str, pdf: bytes | None, pdf_name: str, headers: dict | None = None) -> EmailMessage:
    for value in (to, subject, *(headers or {}).values()):
        if re.search(r"[\r\n]", value):
            raise GmailError("Line breaks are not allowed in the recipient, subject or headers")
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, subject
    for k, v in (headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    if pdf:
        msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=pdf_name)
    return msg


async def send_message(refresh_token_enc: str, msg: EmailMessage, thread_id: str | None = None) -> dict:
    token = await access_token(refresh_token_enc)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(SEND_URL, headers={"Authorization": f"Bearer {token}"}, json={"raw": raw, **({"threadId": thread_id} if thread_id else {})})
    except httpx.TimeoutException as exc:
        raise AmbiguousSend("No answer from Gmail. Check your Sent folder before trying again.") from exc
    except httpx.HTTPError as exc:
        raise GmailError("Could not reach Gmail") from exc
    if r.status_code in (401, 403):
        raise GmailError("Gmail refused the send. Reconnect Gmail in Settings.")
    if r.status_code >= 500:
        raise AmbiguousSend("Gmail had an error. Check your Sent folder before trying again.")
    if r.status_code != 200:
        raise GmailError(f"Gmail answered {r.status_code}")
    data = r.json()
    return {"id": data.get("id"), "thread_id": data.get("threadId")}


READ_HEADERS = ["From", "Subject", "Message-ID", "Auto-Submitted", "Precedence", "X-Autoreply"]


async def get_thread(refresh_token_enc: str, thread_id: str) -> list[dict]:
    """Reads one thread as headers, labels and Gmail's short snippet. Bodies are not requested and the scope cannot read them."""
    token = await access_token(refresh_token_enc)
    params = [("format", "metadata")] + [("metadataHeaders", h) for h in READ_HEADERS]
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(THREAD_URL.format(thread_id), headers={"Authorization": f"Bearer {token}"}, params=params)
    except httpx.HTTPError as exc:
        raise GmailError("Could not reach Gmail") from exc
    if r.status_code == 404:
        return []
    if r.status_code in (401, 403):
        raise GmailError("Gmail refused to read replies. Turn on reply detection again in Settings.")
    if r.status_code != 200:
        raise GmailError(f"Gmail answered {r.status_code}")
    out = []
    for m in r.json().get("messages", []):
        headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
        out.append({"id": m["id"], "internal_ms": int(m.get("internalDate", 0)), "snippet": m.get("snippet", ""), "headers": headers, "labels": m.get("labelIds", [])})
    return out
