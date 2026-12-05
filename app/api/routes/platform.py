from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.core.database import get_db_session
from app.models.identity import User
from app.models.platform import AuditLog, UsageRecord

router = APIRouter(tags=["observability"])


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/usage",
)
async def usage_summary(
    organization_id: UUID,
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    rows = await session.execute(
        select(UsageRecord.operation, func.coalesce(func.sum(UsageRecord.units), 0))
        .where(
            UsageRecord.organization_id == organization_id,
            UsageRecord.workspace_id == workspace_id,
        )
        .group_by(UsageRecord.operation)
    )
    return {
        "usage": [
            {"operation": operation, "units": int(units)}
            for operation, units in rows
        ]
    }


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/audit",
)
async def audit_logs(
    organization_id: UUID,
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    logs = await session.scalars(
        select(AuditLog)
        .where(
            AuditLog.organization_id == organization_id,
            AuditLog.workspace_id == workspace_id,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": str(log.id),
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "details": log.details,
            "created_at": log.created_at,
        }
        for log in logs
    ]
