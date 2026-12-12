import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models import CompanyBoard, Job, JobSource
from app.sources import adapters
from app.sources.normalize import NormalizedJob, canonical_hash

log = logging.getLogger(__name__)
FEED_STALE_DAYS = 14


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


async def upsert_jobs(session: AsyncSession, key: str, jobs: list[NormalizedJob], now: datetime) -> int:
    existing = {j.external_id: j for j in (await session.execute(select(Job).where(Job.source == key))).scalars()}
    hashes = {canonical_hash(j.company_name, j.title) for j in jobs}
    others: dict[str, int] = {}
    if hashes:
        rows = await session.execute(select(Job.canonical_hash, Job.id).where(
            Job.canonical_hash.in_(hashes), Job.source != key, Job.duplicate_of_id.is_(None)).order_by(Job.first_seen_at.desc()))
        for h, jid in rows:
            others[h] = jid  # oldest ends last, so the earliest listing wins
    new = 0
    seen: set[str] = set()
    for nj in jobs:
        if nj.external_id in seen or not nj.title or not nj.url:
            continue
        seen.add(nj.external_id)
        h = canonical_hash(nj.company_name, nj.title)
        fields = dict(
            board=nj.board, title=nj.title[:300], company_name=(nj.company_name or "Unknown")[:200], company_logo=nj.company_logo,
            url=nj.url, apply_url=nj.apply_url, description=nj.description, location_raw=(nj.location_raw or None) and nj.location_raw[:300],
            remote_type=nj.remote_type, remote_regions=nj.remote_regions, employment_type=nj.employment_type, seniority=nj.seniority,
            salary_min=nj.salary_min, salary_max=nj.salary_max, salary_currency=nj.salary_currency, tags=nj.tags, posted_at=nj.posted_at,
            canonical_hash=h, last_seen_at=now, is_active=True)
        row = existing.get(nj.external_id)
        if row:
            for k, v in fields.items():
                setattr(row, k, v)
        else:
            session.add(Job(source=key, external_id=nj.external_id, first_seen_at=now, duplicate_of_id=others.get(h), **fields))
            new += 1
    return new


async def sync_source(key: str, *, force: bool = False) -> dict:
    """Fetch one source and store the result. Honors each source's minimum interval unless forced."""
    sd = adapters.SOURCES[key]
    async with SessionLocal() as session:
        state = await session.get(JobSource, key) or JobSource(key=key)
        session.add(state)
        now = utcnow()
        last = aware(state.last_attempt_at)
        if not force and last and now - last < timedelta(minutes=sd.min_interval_minutes):
            return {"skipped": True, "next_allowed": (last + timedelta(minutes=sd.min_interval_minutes)).isoformat()}
        if state.running and last and now - last < timedelta(minutes=15):
            return {"skipped": True, "reason": "already running"}
        state.running, state.last_attempt_at = True, now
        await session.commit()

        errors: list[str] = []
        new_total = 0
        try:
            async with adapters.client() as c:
                if sd.kind == "feed":
                    jobs = await sd.fetch(c)  # type: ignore[misc]
                    new_total = await upsert_jobs(session, key, jobs, now)
                    await session.execute(update(Job).where(Job.source == key, Job.last_seen_at < now - timedelta(days=FEED_STALE_DAYS)).values(is_active=False))
                else:
                    boards = (await session.execute(select(CompanyBoard).where(CompanyBoard.provider == key))).scalars().all()
                    if not boards:
                        state.last_error, state.running = None, False
                        await session.commit()
                        return {"skipped": True, "reason": "no boards added"}
                    ok = 0
                    for b in boards:
                        try:
                            jobs = await adapters.fetch_board(c, key, b.token, b.company_name)
                        except adapters.SourceError as exc:
                            errors.append(f"{b.token}: {exc}")
                            continue
                        ok += 1
                        new_total += await upsert_jobs(session, key, jobs, now)
                        await session.execute(update(Job).where(Job.source == key, Job.board == b.token, Job.last_seen_at < now).values(is_active=False))
                    if ok == 0:
                        raise adapters.SourceError("; ".join(errors))
            state.last_success_at, state.last_new_count = now, new_total
            state.last_error = "; ".join(errors) or None
        except adapters.SourceError as exc:
            state.last_error = str(exc)[:500]
        except Exception as exc:  # noqa: BLE001
            log.exception("sync failed for %s", key)
            state.last_error = f"Unexpected error: {type(exc).__name__}"
        state.running = False
        await session.commit()
        return {"new": new_total, "error": state.last_error}


async def sync_all() -> dict:
    return {k: await sync_source(k) for k in adapters.SOURCES}


async def sync_and_score(key: str) -> dict:
    from app.matching.service import score_all_users  # local import avoids a cycle at startup

    result = await sync_source(key)
    if result.get("new"):
        await score_all_users()
    return result
