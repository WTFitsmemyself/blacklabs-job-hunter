import hashlib
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.config import settings
from app.db import SessionLocal
from app.matching import ai, rules
from app.models import Job, JobMatch, Preferences, Profile

log = logging.getLogger(__name__)
_running: set[int] = set()
_info: dict[int, dict] = {}
AI_MIN_RULE_SCORE = 55
SEND_KEYS = {"sending_enabled", "daily_send_cap", "send_delay_seconds", "follow_up_days"}


async def load_inputs(session: AsyncSession, user_id: int) -> tuple[dict | None, dict, str | None]:
    p = (await session.execute(select(Profile).where(Profile.user_id == user_id))).scalar_one_or_none()
    pr = (await session.execute(select(Preferences).where(Preferences.user_id == user_id))).scalar_one_or_none()
    profile, prefs = (p.data if p else None), (pr.data if pr else {})
    prefs_for_hash = {k: v for k, v in prefs.items() if k not in SEND_KEYS}
    ready = bool(profile and (profile.get("skills") or profile.get("experience")))
    h = hashlib.sha1(json.dumps([profile, prefs_for_hash, rules.VERSION], sort_keys=True, default=str).encode()).hexdigest() if ready else None
    return (profile if ready else None), prefs, h


def match_fields(res: rules.RuleResult) -> dict:
    return dict(score=res.score, skills_score=res.sub["skills"], experience_score=res.sub["experience"], seniority_score=res.sub["seniority"],
                industry_score=res.sub["industry"], remote_score=res.sub["remote"], gate_failed=res.gate)


async def score_user(user_id: int, ai_limit: int = 15) -> dict:
    if user_id in _running:
        return {"skipped": "already running"}
    _running.add(user_id)
    try:
        async with SessionLocal() as session:
            profile, prefs, h = await load_inputs(session, user_id)
            if not profile or not h:
                return {"skipped": "no profile"}
            ctx = rules.build_ctx(profile, prefs)
            jobs = (await session.execute(select(Job).where(Job.is_active.is_(True), Job.duplicate_of_id.is_(None), Job.remote_type == "remote"))).scalars().all()
            existing = {m.job_id: m for m in (await session.execute(select(JobMatch).where(JobMatch.user_id == user_id))).scalars()}
            n = 0
            for job in jobs:
                m = existing.get(job.id)
                if m and m.profile_hash == h:
                    continue
                res = rules.score_job(job, ctx)
                fields = match_fields(res)
                reasons = {"summary": None, "strengths": [], "gaps": [], "notes": res.notes}
                if m:
                    for k, v in fields.items():
                        setattr(m, k, v)
                    m.profile_hash, m.method, m.reasons = h, "rules", reasons
                else:
                    session.add(JobMatch(user_id=user_id, job_id=job.id, profile_hash=h, method="rules", reasons=reasons, **fields))
                n += 1
                if n % 500 == 0:
                    await session.commit()
            await session.commit()

            reviewed, error = 0, None
            if settings.ai_matching_enabled and ai_limit > 0:
                rows = (await session.execute(
                    select(JobMatch, Job).join(Job, Job.id == JobMatch.job_id).where(
                        JobMatch.user_id == user_id, JobMatch.profile_hash == h, JobMatch.gate_failed.is_(None),
                        JobMatch.method == "rules", JobMatch.score >= AI_MIN_RULE_SCORE).order_by(JobMatch.score.desc()).limit(ai_limit))).all()
                fails = 0
                for m, job in rows:
                    try:
                        res = await ai.judge(job, profile, prefs, ctx.years)
                    except (llm.LLMUnavailable, llm.LLMBadOutput) as exc:
                        error, fails = str(exc), fails + 1
                        if isinstance(exc, llm.LLMUnavailable) or fails >= 3:
                            break
                        continue
                    sub = {"skills": m.skills_score, "experience": m.experience_score, "seniority": m.seniority_score,
                           "industry": m.industry_score, "remote": m.remote_score, **res["sub"]}
                    m.skills_score, m.experience_score, m.seniority_score, m.industry_score = (sub[k] for k in ("skills", "experience", "seniority", "industry"))
                    m.score, m.method = rules.overall(sub), "ai"
                    m.reasons = {"summary": res["summary"], "strengths": res["strengths"], "gaps": res["gaps"], "notes": (m.reasons or {}).get("notes", [])}
                    reviewed += 1
                    await session.commit()
            _info[user_id] = {"ai_error": error, "last_run": datetime.now(timezone.utc).isoformat()}
            return {"scored": n, "ai_reviewed": reviewed, "ai_error": error}
    except Exception:  # noqa: BLE001
        log.exception("scoring failed")
        return {"error": "Unexpected error while scoring"}
    finally:
        _running.discard(user_id)


async def score_all_users(ai_limit: int = 15) -> None:
    async with SessionLocal() as session:
        ids = [uid for (uid,) in (await session.execute(select(Profile.user_id))).all()]
    for uid in ids:
        await score_user(uid, ai_limit)


async def status(session: AsyncSession, user_id: int) -> dict:
    profile, prefs, h = await load_inputs(session, user_id)
    live = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None), Job.remote_type == "remote"]
    total = (await session.execute(select(func.count()).select_from(Job).where(*live))).scalar_one()
    base = [JobMatch.user_id == user_id, JobMatch.profile_hash == (h or "none")]
    scored = (await session.execute(select(func.count()).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(*base, *live))).scalar_one()
    fits = (await session.execute(select(func.count()).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(*base, *live, JobMatch.gate_failed.is_(None)))).scalar_one()
    reviewed = (await session.execute(select(func.count()).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(*base, *live, JobMatch.method == "ai"))).scalar_one()
    pending = (await session.execute(select(func.count()).select_from(JobMatch).join(Job, Job.id == JobMatch.job_id).where(
        *base, *live, JobMatch.gate_failed.is_(None), JobMatch.method == "rules", JobMatch.score >= AI_MIN_RULE_SCORE))).scalar_one()
    info = _info.get(user_id, {})
    return {
        "profile_ready": profile is not None, "countries_set": bool(prefs.get("work_countries")), "ai_enabled": settings.ai_matching_enabled,
        "jobs": total, "scored": scored, "fits": fits, "rejected": scored - fits, "ai_reviewed": reviewed, "ai_pending": pending,
        "running": user_id in _running, "ai_error": info.get("ai_error"), "last_run": info.get("last_run"),
    }
