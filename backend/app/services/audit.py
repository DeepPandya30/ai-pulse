from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import client_ip
from app.models import AuditLog, User


def audit(db: AsyncSession, request: Request, actor: User, action: str, target_type: str | None = None,
          target_id: object = None, **details) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details=details,
            ip=client_ip(request),
        )
    )
