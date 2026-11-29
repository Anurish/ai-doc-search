from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.api.schemas import WorkflowResponse, WorkflowResumeRequest, WorkflowStartRequest
from app.core.database import get_db_session
from app.models.identity import User
from app.models.workflows import WorkflowCheckpoint, WorkflowRun
from app.workflows.graphs import build_workflow_graph

router = APIRouter(tags=["workflows"])


def save_checkpoints(
    session: AsyncSession,
    workflow_run: WorkflowRun,
    history: list[dict],
) -> None:
    for sequence, checkpoint in enumerate(history, start=1):
        session.add(
            WorkflowCheckpoint(
                workflow_run_id=workflow_run.id,
                sequence=sequence,
                node_name=checkpoint["node"],
                state=checkpoint,
            )
        )


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/workflows",
    response_model=WorkflowResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_workflow(
    organization_id: UUID,
    workspace_id: UUID,
    request: WorkflowStartRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> WorkflowRun:
    await require_workspace_access(organization_id, workspace_id, user, session)
    graph = build_workflow_graph()
    state = graph.invoke(
        {
            "kind": request.kind,
            "input": request.input,
            "approved": False,
            "history": [],
        }
    )

    run = WorkflowRun(
        organization_id=organization_id,
        workspace_id=workspace_id,
        owner_id=user.id,
        kind=request.kind,
        status=state["status"],
        state=state,
    )
    session.add(run)
    await session.flush()
    save_checkpoints(session, run, state.get("history", []))
    await session.commit()
    await session.refresh(run)
    return run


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


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/workflows/{run_id}/resume",
    response_model=WorkflowResponse,
)
async def resume_workflow(
    organization_id: UUID,
    workspace_id: UUID,
    run_id: UUID,
    request: WorkflowResumeRequest,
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
    if run.status != "waiting_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workflow is not waiting for approval",
        )
    if not request.approved:
        run.status = "cancelled"
        run.state = {**run.state, "status": "cancelled", "approved": False}
        await session.commit()
        await session.refresh(run)
        return run

    state = dict(run.state)
    state["approved"] = True
    state["status"] = "running"
    state["history"] = []
    graph = build_workflow_graph()
    resumed = graph.invoke(state)
    run.status = resumed["status"]
    run.state = resumed
    await session.execute(
        WorkflowCheckpoint.__table__.delete().where(
            WorkflowCheckpoint.workflow_run_id == run.id
        )
    )
    save_checkpoints(session, run, resumed.get("history", []))
    await session.commit()
    await session.refresh(run)
    return run
