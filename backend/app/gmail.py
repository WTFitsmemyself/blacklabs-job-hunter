"""Gmail sending through the official API with the narrow gmail.send scope. Tokens are stored encrypted."""
import base64
import re
from email.message import EmailMessage

import httpx

from app.config import settings
from app.security import decrypt

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE = "openid email https://www.googleapis.com/auth/gmail.send"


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


def build_message(to: str, subject: str, body: str, pdf: bytes | None, pdf_name: str) -> EmailMessage:
    for value in (to, subject):
        if re.search(r"[\r\n]", value):
            raise GmailError("Line breaks are not allowed in the recipient or subject")
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body)
    if pdf:
        msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=pdf_name)
    return msg


async def send_message(refresh_token_enc: str, msg: EmailMessage) -> dict:
    token = await access_token(refresh_token_enc)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(SEND_URL, headers={"Authorization": f"Bearer {token}"}, json={"raw": raw})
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
