import asyncio

from celery import Celery

from app.config import settings
from app.sync import sync_all, sync_source

celery_app = Celery("blacklabs", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.beat_schedule = {
    "sync-all-sources": {"task": "app.worker.run_sync_all", "schedule": settings.sync_interval_hours * 3600},
}
celery_app.conf.timezone = "UTC"


@celery_app.task(name="app.worker.run_sync_all")
def run_sync_all():
    return asyncio.run(sync_all())


@celery_app.task(name="app.worker.run_sync_source")
def run_sync_source(key: str):
    return asyncio.run(sync_source(key))
