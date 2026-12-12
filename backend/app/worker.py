import asyncio

from celery import Celery

from app.config import settings
from app.matching.service import score_all_users
from app.sync import sync_all, sync_and_score

celery_app = Celery("blacklabs", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.beat_schedule = {
    "sync-all-sources": {"task": "app.worker.run_sync_all", "schedule": settings.sync_interval_hours * 3600},
}
celery_app.conf.timezone = "UTC"


@celery_app.task(name="app.worker.run_sync_all")
def run_sync_all():
    async def go():
        result = await sync_all()
        await score_all_users()
        return result
    return asyncio.run(go())


@celery_app.task(name="app.worker.run_sync_source")
def run_sync_source(key: str):
    return asyncio.run(sync_and_score(key))
