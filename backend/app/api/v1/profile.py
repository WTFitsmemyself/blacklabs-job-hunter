import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.api.v1.auth import current_user
from app.config import settings
from app.db import SessionLocal, get_session
from app.models import Preferences, Profile, Resume
from app.matching.service import score_user
from app.resume_parser import parse_resume_file
from app.schemas import PreferencesData, ProfileData

router = APIRouter(tags=["profile"])


def resume_dir() -> Path:
    d = Path(settings.data_dir) / "resumes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resume_out(r: Resume) -> dict:
    return {
        "id": r.id, "filename": r.filename, "status": r.status, "error": r.error, "is_primary": r.is_primary,
        "size": r.size, "created_at": r.created_at.isoformat() if r.created_at else None, "parsed": r.parsed_json is not None,
    }


async def owned_resume(session: AsyncSession, user_id: int, resume_id: int) -> Resume:
    r = await session.get(Resume, resume_id)
    if not r or r.user_id != user_id:
        raise HTTPException(404, "Resume not found")
    return r


async def run_parse(resume_id: int) -> None:
    async with SessionLocal() as session:
        r = await session.get(Resume, resume_id)
        if not r:
            return
        r.status, r.error = "parsing", None
        await session.commit()
        created = False
        try:
            text, data = await parse_resume_file(resume_dir() / r.file_key)
            r.text, r.parsed_json, r.status = text, data, "parsed"
            profile = (await session.execute(select(Profile).where(Profile.user_id == r.user_id))).scalar_one_or_none()
            # Fill the profile automatically only the first time. After that the user decides.
            if profile is None:
                session.add(Profile(user_id=r.user_id, data=data, source_resume_id=r.id))
                created = True
        except (ValueError, llm.LLMUnavailable, llm.LLMBadOutput) as exc:
            r.status, r.error = "failed", str(exc)
        except Exception:  # noqa: BLE001
            r.status, r.error = "failed", "Unexpected error while reading this resume"
        await session.commit()
        if created:
            await score_user(r.user_id)


@router.get("/resumes")
async def list_resumes(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Resume).where(Resume.user_id == user["id"]).order_by(Resume.created_at.desc()))).scalars()
    return [resume_out(r) for r in rows]


@router.post("/resumes", status_code=201)
async def upload_resume(file: UploadFile, tasks: BackgroundTasks, user: dict = Depends(current_user),
                        session: AsyncSession = Depends(get_session)):
    blob = await file.read(settings.max_resume_mb * 1024 * 1024 + 1)
    if len(blob) > settings.max_resume_mb * 1024 * 1024:
        raise HTTPException(413, f"Resume must be under {settings.max_resume_mb} MB")
    if not blob.startswith(b"%PDF-"):
        raise HTTPException(415, "Upload a PDF file")
    digest = hashlib.sha256(blob).hexdigest()
    existing = (await session.execute(select(Resume).where(Resume.user_id == user["id"], Resume.sha256 == digest))).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "This exact file is already uploaded")
    key = f"{uuid.uuid4().hex}.pdf"
    (resume_dir() / key).write_bytes(blob)
    has_primary = (await session.execute(select(Resume.id).where(Resume.user_id == user["id"], Resume.is_primary))).first()
    r = Resume(user_id=user["id"], filename=(file.filename or "resume.pdf")[:255], file_key=key, sha256=digest,
               size=len(blob), is_primary=not has_primary)
    session.add(r)
    await session.commit()
    tasks.add_task(run_parse, r.id)
    return resume_out(r)


@router.get("/resumes/{resume_id}")
async def get_resume(resume_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await owned_resume(session, user["id"], resume_id)
    return {**resume_out(r), "parsed_json": r.parsed_json}


@router.get("/resumes/{resume_id}/file")
async def download_resume(resume_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await owned_resume(session, user["id"], resume_id)
    return FileResponse(resume_dir() / r.file_key, media_type="application/pdf", filename=r.filename)


@router.post("/resumes/{resume_id}/reparse")
async def reparse(resume_id: int, tasks: BackgroundTasks, user: dict = Depends(current_user),
                  session: AsyncSession = Depends(get_session)):
    r = await owned_resume(session, user["id"], resume_id)
    r.status, r.error = "pending", None
    await session.commit()
    tasks.add_task(run_parse, r.id)
    return resume_out(r)


@router.post("/resumes/{resume_id}/primary")
async def make_primary(resume_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await owned_resume(session, user["id"], resume_id)
    await session.execute(update(Resume).where(Resume.user_id == user["id"]).values(is_primary=False))
    r.is_primary = True
    await session.commit()
    return resume_out(r)


@router.delete("/resumes/{resume_id}", status_code=204)
async def delete_resume(resume_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    r = await owned_resume(session, user["id"], resume_id)
    (resume_dir() / r.file_key).unlink(missing_ok=True)
    was_primary = r.is_primary
    await session.delete(r)
    await session.commit()
    if was_primary:
        nxt = (await session.execute(select(Resume).where(Resume.user_id == user["id"]).order_by(Resume.created_at.desc()))).scalars().first()
        if nxt:
            nxt.is_primary = True
            await session.commit()


@router.get("/profile")
async def get_profile(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    p = (await session.execute(select(Profile).where(Profile.user_id == user["id"]))).scalar_one_or_none()
    return {"exists": p is not None, "source_resume_id": p.source_resume_id if p else None,
            "data": ProfileData.model_validate(p.data if p else {}).model_dump()}


@router.put("/profile")
async def save_profile(body: ProfileData, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    p = (await session.execute(select(Profile).where(Profile.user_id == user["id"]))).scalar_one_or_none()
    if p is None:
        p = Profile(user_id=user["id"], data=body.model_dump())
        session.add(p)
    else:
        p.data = body.model_dump()
    await session.commit()
    tasks.add_task(score_user, user["id"])
    return {"exists": True, "source_resume_id": p.source_resume_id, "data": p.data}


@router.post("/profile/apply-resume/{resume_id}")
async def apply_resume(resume_id: int, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Replace the profile with what was parsed from this resume. The UI asks for confirmation first."""
    r = await owned_resume(session, user["id"], resume_id)
    if r.parsed_json is None:
        raise HTTPException(409, "This resume has not been parsed yet")
    p = (await session.execute(select(Profile).where(Profile.user_id == user["id"]))).scalar_one_or_none()
    if p is None:
        p = Profile(user_id=user["id"], data=r.parsed_json, source_resume_id=r.id)
        session.add(p)
    else:
        p.data, p.source_resume_id = r.parsed_json, r.id
    await session.commit()
    tasks.add_task(score_user, user["id"])
    return {"exists": True, "source_resume_id": r.id, "data": p.data}


@router.get("/preferences")
async def get_preferences(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    p = (await session.execute(select(Preferences).where(Preferences.user_id == user["id"]))).scalar_one_or_none()
    return PreferencesData.model_validate(p.data if p else {}).model_dump()


@router.put("/preferences")
async def save_preferences(body: PreferencesData, tasks: BackgroundTasks, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    p = (await session.execute(select(Preferences).where(Preferences.user_id == user["id"]))).scalar_one_or_none()
    if p is None:
        session.add(Preferences(user_id=user["id"], data=body.model_dump()))
    else:
        p.data = body.model_dump()
    await session.commit()
    tasks.add_task(score_user, user["id"])
    return body.model_dump()
