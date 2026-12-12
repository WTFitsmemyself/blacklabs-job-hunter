import re
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import String, and_, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.db import get_session
from app.matching.service import load_inputs
from app.models import CompanyBoard, Job, JobMatch, JobSource, JobState
from app.sources import adapters
from app.sync import aware, sync_and_score, utcnow

router = APIRouter(tags=["jobs"])
REGIONS = ["Worldwide", "Europe", "North America", "Latin America", "Middle East", "Asia", "Africa", "Oceania"]


# ---------- sources ----------

async def source_statuses(session: AsyncSession) -> list[dict]:
    states = {s.key: s for s in (await session.execute(select(JobSource))).scalars()}
    counts = dict((await session.execute(select(Job.source, func.count()).where(Job.is_active, Job.duplicate_of_id.is_(None)).group_by(Job.source))).all())
    boards = dict((await session.execute(select(CompanyBoard.provider, func.count()).group_by(CompanyBoard.provider))).all())
    out = []
    for sd in adapters.SOURCES.values():
        st = states.get(sd.key)
        last = aware(st.last_attempt_at) if st else None
        if st and st.last_success_at:
            status = "connected"
            detail = "Last sync worked" + (f", with problems: {st.last_error}" if st.last_error else "")
        elif st and st.last_error:
            status, detail = "unavailable", st.last_error
        elif sd.kind == "boards" and not boards.get(sd.key):
            status, detail = "disconnected", "No company boards added yet"
        else:
            status, detail = "disconnected", "Not synced yet"
        out.append({
            "key": sd.key, "name": sd.name, "home": sd.home, "kind": sd.kind, "status": status, "detail": detail,
            "job_count": counts.get(sd.key, 0), "last_new_count": st.last_new_count if st else 0,
            "last_success_at": aware(st.last_success_at).isoformat() if st and st.last_success_at else None,
            "min_interval_minutes": sd.min_interval_minutes,
            "next_allowed_at": (last + timedelta(minutes=sd.min_interval_minutes)).isoformat() if last else None,
            "running": bool(st and st.running),
        })
    return out


@router.get("/sources")
async def list_sources(_: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await source_statuses(session)


@router.post("/sources/{key}/sync", status_code=202)
async def trigger_sync(key: str, tasks: BackgroundTasks, _: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    sd = adapters.SOURCES.get(key)
    if not sd:
        raise HTTPException(404, "Unknown source")
    st = await session.get(JobSource, key)
    last = aware(st.last_attempt_at) if st else None
    if last and utcnow() - last < timedelta(minutes=sd.min_interval_minutes):
        nxt = last + timedelta(minutes=sd.min_interval_minutes)
        raise HTTPException(429, f"{sd.name} asks for at most one sync every {sd.min_interval_minutes // 60 or 1} hours. Next sync allowed at {nxt:%H:%M} UTC.")
    tasks.add_task(sync_and_score, key)
    return {"queued": key}


# ---------- company boards ----------

class BoardIn(BaseModel):
    provider: Literal["greenhouse", "lever", "ashby"]
    token: str
    company_name: str | None = None


@router.get("/boards")
async def list_boards(_: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(CompanyBoard).order_by(CompanyBoard.provider, CompanyBoard.company_name))).scalars()
    return [{"id": b.id, "provider": b.provider, "token": b.token, "company_name": b.company_name} for b in rows]


@router.post("/boards", status_code=201)
async def add_board(body: BoardIn, _: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    token = body.token.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", token):
        raise HTTPException(422, "Board name can only contain letters, numbers, dots, dashes and underscores")
    dup = (await session.execute(select(CompanyBoard).where(CompanyBoard.provider == body.provider, CompanyBoard.token == token))).scalar_one_or_none()
    if dup:
        raise HTTPException(409, "This board is already added")
    try:
        async with adapters.client() as c:
            api_name = await adapters.board_name(c, body.provider, token)
    except adapters.SourceError:
        raise HTTPException(400, "That board was not found. Check the name in the company's careers page URL.")
    name = (body.company_name or api_name or token).strip()[:200]
    b = CompanyBoard(provider=body.provider, token=token, company_name=name)
    session.add(b)
    await session.commit()
    return {"id": b.id, "provider": b.provider, "token": b.token, "company_name": b.company_name}


@router.delete("/boards/{board_id}", status_code=204)
async def remove_board(board_id: int, _: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    b = await session.get(CompanyBoard, board_id)
    if b:
        await session.execute(delete(Job).where(Job.source == b.provider, Job.board == b.token))
        await session.delete(b)
        await session.commit()


# ---------- jobs ----------

def match_out(m: JobMatch | None) -> dict | None:
    if m is None:
        return None
    r = m.reasons or {}
    return {"score": m.score, "method": m.method, "gate_failed": m.gate_failed, "skills": m.skills_score, "experience": m.experience_score,
            "seniority": m.seniority_score, "industry": m.industry_score, "remote": m.remote_score,
            "summary": r.get("summary"), "strengths": r.get("strengths", []), "gaps": r.get("gaps", []), "notes": r.get("notes", [])}


def job_out(j: Job, state: str | None, m: JobMatch | None = None, full: bool = False) -> dict:
    sd = adapters.SOURCES.get(j.source)
    d = {
        "id": j.id, "title": j.title, "company_name": j.company_name, "company_logo": j.company_logo, "url": j.url,
        "apply_url": j.apply_url or j.url, "location_raw": j.location_raw, "remote_type": j.remote_type,
        "remote_regions": j.remote_regions or [], "employment_type": j.employment_type, "seniority": j.seniority,
        "salary_min": j.salary_min, "salary_max": j.salary_max, "salary_currency": j.salary_currency, "tags": (j.tags or [])[:8],
        "posted_at": (aware(j.posted_at) or aware(j.first_seen_at)).isoformat(), "posted_known": j.posted_at is not None,
        "source": j.source, "source_name": sd.name if sd else j.source, "source_home": sd.home if sd else None, "state": state,
        "snippet": (j.description or "")[:280], "match": match_out(m),
    }
    if full:
        d["description"] = j.description
    return d


def like_json(col, value: str):
    return cast(col, String).like(f'%"{value}"%')


@router.get("/jobs")
async def list_jobs(
    q: str | None = None, region: str | None = None, remote: Literal["remote", "any"] = "remote",
    employment_type: str | None = None, seniority: str | None = None, source: str | None = None,
    salary_min: int | None = Query(None, ge=0), posted_within_days: int | None = Query(None, ge=1, le=365),
    state: Literal["saved", "dismissed", "all"] | None = None, sort: Literal["newest", "salary", "match"] = "newest",
    min_score: int | None = Query(None, ge=0, le=100), matched: bool = False, hide_rejected: bool = False,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
    user: dict = Depends(current_user), session: AsyncSession = Depends(get_session),
):
    when = func.coalesce(Job.posted_at, Job.first_seen_at)
    conds = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None)]
    if remote == "remote":
        conds.append(Job.remote_type == "remote")
    if q:
        for term in q.split()[:6]:
            p = f"%{term}%"
            conds.append(or_(Job.title.ilike(p), Job.company_name.ilike(p), cast(Job.tags, String).ilike(p), Job.description.ilike(p)))
    if region and region in REGIONS:
        conds.append(like_json(Job.remote_regions, "Worldwide") if region == "Worldwide"
                     else or_(like_json(Job.remote_regions, region), like_json(Job.remote_regions, "Worldwide")))
    if employment_type:
        conds.append(Job.employment_type.in_(employment_type.split(",")))
    if seniority:
        conds.append(Job.seniority.in_(seniority.split(",")))
    if source:
        conds.append(Job.source.in_(source.split(",")))
    if salary_min:
        conds.append(or_(Job.salary_max >= salary_min, Job.salary_min >= salary_min))
    if posted_within_days:
        conds.append(when >= utcnow() - timedelta(days=posted_within_days))

    st = JobState.state
    _, _, h = await load_inputs(session, user["id"])
    base = (select(Job, st, JobMatch)
            .outerjoin(JobState, and_(JobState.job_id == Job.id, JobState.user_id == user["id"]))
            .outerjoin(JobMatch, and_(JobMatch.job_id == Job.id, JobMatch.user_id == user["id"], JobMatch.profile_hash == (h or "none")))
            .where(*conds))
    if matched or min_score is not None:
        base = base.where(JobMatch.id.is_not(None), JobMatch.gate_failed.is_(None))
    if min_score is not None:
        base = base.where(JobMatch.score >= min_score)
    if hide_rejected:
        base = base.where(or_(JobMatch.id.is_(None), JobMatch.gate_failed.is_(None)))
    if state == "saved":
        base = base.where(st == "saved")
    elif state == "dismissed":
        base = base.where(st == "dismissed")
    elif state != "all":
        base = base.where(or_(st.is_(None), st != "dismissed"))

    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    if sort == "salary":
        order = [func.coalesce(Job.salary_max, Job.salary_min).desc().nulls_last(), when.desc()]
    elif sort == "match":
        order = [JobMatch.score.desc().nulls_last(), when.desc(), Job.id.desc()]
    else:
        order = [when.desc(), Job.id.desc()]
    rows = (await session.execute(base.order_by(*order).limit(page_size).offset((page - 1) * page_size))).all()
    return {"items": [job_out(j, s, m) for j, s, m in rows], "total": total, "page": page, "pages": max(1, -(-total // page_size))}


@router.get("/jobs/{job_id}")
async def get_job(job_id: int, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    j = await session.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Job not found")
    s = (await session.execute(select(JobState.state).where(JobState.job_id == job_id, JobState.user_id == user["id"]))).scalar_one_or_none()
    _, _, h = await load_inputs(session, user["id"])
    m = (await session.execute(select(JobMatch).where(JobMatch.job_id == job_id, JobMatch.user_id == user["id"], JobMatch.profile_hash == (h or "none")))).scalar_one_or_none()
    return job_out(j, s, m, full=True)


class StateIn(BaseModel):
    state: Literal["saved", "dismissed", "none"]


@router.post("/jobs/{job_id}/state")
async def set_state(job_id: int, body: StateIn, user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    if not await session.get(Job, job_id):
        raise HTTPException(404, "Job not found")
    row = (await session.execute(select(JobState).where(JobState.job_id == job_id, JobState.user_id == user["id"]))).scalar_one_or_none()
    if body.state == "none":
        if row:
            await session.delete(row)
    elif row:
        row.state = body.state
    else:
        session.add(JobState(user_id=user["id"], job_id=job_id, state=body.state))
    await session.commit()
    return {"state": None if body.state == "none" else body.state}
