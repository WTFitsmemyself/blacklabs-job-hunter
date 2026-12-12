import re
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.applications.service import EMAIL_RE
from app.audit import audit
from app.contacts import discover as disc
from app.db import get_session
from app.models import Contact, Job
from app.sources import adapters

router = APIRouter(tags=["contacts"])


def contact_out(c: Contact, job: Job | None = None) -> dict:
    d = {"id": c.id, "job_id": c.job_id, "company_name": c.company_name, "name": c.name, "role": c.role, "email": c.email, "kind": c.kind,
         "source_url": c.source_url, "source_type": c.source_type, "status": c.status}
    if job:
        d["job_title"] = job.title
    return d


@router.get("/jobs/{job_id}/contacts")
async def job_contacts(job_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Contact).where(Contact.user_id == user["id"], Contact.job_id == job_id))).scalars()
    return [contact_out(c) for c in rows]


@router.post("/jobs/{job_id}/contacts/discover")
async def discover_contacts(job_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    job = await session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    sd = adapters.SOURCES.get(job.source)
    host = re.sub(r"^www\.", "", urlparse(sd.home).hostname or "") if sd else None
    found = await disc.discover(job, host)
    have = {c.email for c in (await session.execute(select(Contact).where(Contact.user_id == user["id"], Contact.job_id == job_id))).scalars()}
    new = 0
    for f in found:
        if f["email"] not in have:
            session.add(Contact(user_id=user["id"], job_id=job_id, company_name=job.company_name, **f))
            new += 1
    audit(session, user["id"], "system", "contacts_searched", "job", job_id, found=len(found), new=new)
    await session.commit()
    rows = (await session.execute(select(Contact).where(Contact.user_id == user["id"], Contact.job_id == job_id))).scalars()
    return {"new": new, "items": [contact_out(c) for c in rows]}


class ContactIn(BaseModel):
    email: str
    name: str | None = None
    role: str | None = None


@router.post("/jobs/{job_id}/contacts", status_code=201)
async def add_contact(job_id: int, body: ContactIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    job = await session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "That is not a valid email address")
    if (await session.execute(select(Contact).where(Contact.user_id == user["id"], Contact.job_id == job_id, Contact.email == email))).scalar_one_or_none():
        raise HTTPException(409, "This contact is already added")
    c = Contact(user_id=user["id"], job_id=job_id, company_name=job.company_name, name=(body.name or "").strip()[:200] or None,
                role=(body.role or "").strip()[:200] or None, email=email, kind="manual", source_type="user", status="user_provided")
    session.add(c)
    audit(session, user["id"], "user", "contact_added", "job", job_id)
    await session.commit()
    return contact_out(c)


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(contact_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    c = await session.get(Contact, contact_id)
    if c and c.user_id == user["id"]:
        await session.delete(c)
        await session.commit()


@router.get("/contacts")
async def all_contacts(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Contact, Job).join(Job, Job.id == Contact.job_id).where(Contact.user_id == user["id"]).order_by(Contact.retrieved_at.desc()))).all()
    return [contact_out(c, j) for c, j in rows]
