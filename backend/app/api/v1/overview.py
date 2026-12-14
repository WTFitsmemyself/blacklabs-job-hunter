from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.db import get_session
from app.models import Application, Job, Preferences
from app.sync import aware, utcnow

router = APIRouter(prefix="/overview", tags=["overview"])

BUCKET = {"Junior": "junior", "Mid-level": "mid", "Senior": "senior", "Lead": "senior", "Staff": "senior", "Principal": "senior"}


@router.get("")
async def overview(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    live = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None), Job.remote_type == "remote"]
    when = func.coalesce(Job.posted_at, Job.first_seen_at)
    now = utcnow()

    total = (await session.execute(select(func.count()).select_from(Job).where(*live))).scalar_one()
    by_level = Counter({"junior": 0, "mid": 0, "senior": 0})
    for level, n in (await session.execute(select(Job.seniority, func.count()).where(*live).group_by(Job.seniority))).all():
        if level in BUCKET:
            by_level[BUCKET[level]] += n
    new_24h = (await session.execute(select(func.count()).select_from(Job).where(*live, Job.first_seen_at >= now - timedelta(days=1)))).scalar_one()

    days = [(now - timedelta(days=i)).date() for i in range(10, -1, -1)]
    daily = Counter(aware(d).date() for (d,) in (await session.execute(select(when).where(*live, when >= now - timedelta(days=11)))).all() if d)
    daily_list = [daily.get(d, 0) for d in days]

    salary_trend: list[dict] = []
    prefs = (await session.execute(select(Preferences).where(Preferences.user_id == user["id"]))).scalar_one_or_none()
    floor, cur = (prefs.data.get("salary_min"), prefs.data.get("salary_currency")) if prefs else (None, None)
    if floor and cur:
        rows = (await session.execute(select(when, Job.salary_min, Job.salary_max).where(
            *live, Job.salary_currency == cur, (Job.salary_min.is_not(None)) | (Job.salary_max.is_not(None)), when >= now - timedelta(days=190)))).all()
        months: dict[tuple[int, int], list[float]] = {}
        for d, lo, hi in rows:
            d = aware(d)
            vals = [v for v in (lo, hi) if v]
            months.setdefault((d.year, d.month), []).append(sum(vals) / len(vals))
        keys = sorted(k for k, v in months.items() if len(v) >= 3)
        if len(keys) >= 2:
            names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            salary_trend = [{"label": names[m - 1], "you": floor, "market": round(sum(months[(y, m)]) / len(months[(y, m)]))} for y, m in keys]

    sent_n = (await session.execute(select(func.count()).select_from(Application).where(
        Application.user_id == user["id"], Application.status.in_(["sent", "applied_manually", "responded", "interview", "offer", "rejected", "withdrawn"])))).scalar_one()
    resp_n = (await session.execute(select(func.count()).select_from(Application).where(
        Application.user_id == user["id"], Application.status.in_(["responded", "interview", "offer", "rejected"])))).scalar_one()
    return {
        "has_data": total > 0,
        "jobs_by_seniority": {k: (by_level[k] if total else None) for k in ("junior", "mid", "senior")},
        "vacancies": {"total": total if total else None, "delta": new_24h if total else None, "daily": daily_list if total else []},
        "response_index": {"value": round(resp_n / sent_n, 2) if sent_n else None, "offers": sent_n or None, "responses": resp_n if sent_n else None},
        "salary_trend": salary_trend,
    }
