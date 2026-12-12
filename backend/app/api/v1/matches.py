from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import current_user
from app.db import get_session
from app.matching import service

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("/status")
async def match_status(user: dict = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await service.status(session, user["id"])


@router.post("/recompute", status_code=202)
async def recompute(tasks: BackgroundTasks, ai_limit: int = Query(30, ge=0, le=100), user: dict = Depends(current_user)):
    tasks.add_task(service.score_user, user["id"], ai_limit)
    return {"queued": True}
