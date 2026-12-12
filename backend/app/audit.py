from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def audit(session: AsyncSession, user_id: int, actor: str, action: str, entity: str, entity_id: int | None = None, **payload) -> None:
    """Adds an audit row to the current transaction. The caller commits."""
    session.add(AuditLog(user_id=user_id, actor=actor, action=action, entity=entity, entity_id=entity_id, payload=payload))
