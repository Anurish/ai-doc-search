from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.organizations import require_org_member
from app.api.schemas import WorkspaceCreate, WorkspaceResponse
from app.core.database import get_db_session
from app.models.identity import (
    Organization,
    OrganizationRole,
    User,
    Workspace,
    WorkspaceMember,
)

router = APIRouter(tags=["workspaces"])


@router.post(
    "/organizations/{organization_id}/workspaces",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workspace(
    organization_id: UUID,
    request: WorkspaceCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Workspace:
    membership = await require_org_member(organization_id, user, session)
    if membership.role not in {OrganizationRole.OWNER.value, OrganizationRole.ADMIN.value}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")

    organization = await session.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

    existing = await session.scalar(
        select(Workspace).where(
            Workspace.organization_id == organization_id,
            Workspace.slug == request.slug,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Workspace slug exists")

    workspace = Workspace(
        organization_id=organization_id,
        name=request.name,
        slug=request.slug,
    )
    session.add(workspace)
    await session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id,
            role="admin",
        )
    )
    await session.commit()
    await session.refresh(workspace)
    return workspace


@router.get(
    "/organizations/{organization_id}/workspaces",
    response_model=list[WorkspaceResponse],
)
async def list_workspaces(
    organization_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[Workspace]:
    await require_org_member(organization_id, user, session)
    workspaces = await session.scalars(
        select(Workspace)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(Workspace.organization_id == organization_id, Workspace.is_active.is_(True),
               WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    return list(workspaces)
