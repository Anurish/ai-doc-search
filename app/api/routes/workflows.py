from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.api.schemas import WorkflowResponse
from app.core.database import get_db_session
from app.models.identity import User
from app.models.workflows import WorkflowRun

router = APIRouter(tags=["workflows"])


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/workflows",
    response_model=list[WorkflowResponse],
)
async def list_workflows(
    organization_id: UUID,
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[WorkflowRun]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    runs = await session.scalars(
        select(WorkflowRun)
        .where(
            WorkflowRun.organization_id == organization_id,
            WorkflowRun.workspace_id == workspace_id,
            WorkflowRun.owner_id == user.id,
        )
        .order_by(WorkflowRun.created_at.desc())
    )
    return list(runs)


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/workflows/{run_id}",
    response_model=WorkflowResponse,
)
async def get_workflow(
    organization_id: UUID,
    workspace_id: UUID,
    run_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> WorkflowRun:
    await require_workspace_access(organization_id, workspace_id, user, session)
    run = await session.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == run_id,
            WorkflowRun.organization_id == organization_id,
            WorkflowRun.workspace_id == workspace_id,
            WorkflowRun.owner_id == user.id,
        )
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")
    return run
