from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.conversations import execute_chat_turn, require_conversation, resolve_chat_scope
from app.api.routes.documents import require_workspace_access
from app.api.schemas import (
    ResearchWorkflowInput, WorkflowResponse, WorkflowResumeRequest, WorkflowStartRequest,
)
from app.core.config import get_settings
from app.core.database import get_db_session
from app.models.identity import User
from app.models.workflows import WorkflowCheckpoint, WorkflowRun
from app.rag.routing import authorize_document_ids, get_document_metadata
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
    if request.kind == "research":
        try:
            pending = ResearchWorkflowInput.model_validate(request.input)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid research workflow input") from exc
        clarification = await research_clarification(
            pending, organization_id, workspace_id, user, session,
        )
        waiting = "awaiting_clarification" if clarification else "waiting_approval"
        state = {
            "kind": "research", "status": waiting, "approved": False,
            "input": pending.model_copy(update={"allow_cloud": False}).model_dump(mode="json"),
            "clarification": clarification,
            "history": [{"node": "research_gate", "status": waiting}],
        }
    else:
        graph = build_workflow_graph()
        state = graph.invoke(
            {"kind": request.kind, "input": request.input, "approved": False, "history": []},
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
        ).with_for_update()
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")
    if run.kind == "research":
        return await resume_research(run, request, user, session)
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



async def research_clarification(
    pending: ResearchWorkflowInput, organization_id: UUID, workspace_id: UUID,
    user: User, session: AsyncSession,
) -> str | None:
    await require_conversation(organization_id, workspace_id, pending.conversation_id, user, session)
    await authorize_document_ids(
        session, organization_id, workspace_id, pending.document_ids or [], owner_id=user.id,
    )
    docs = await get_document_metadata(session, organization_id, workspace_id, [], owner_id=user.id)
    return resolve_chat_scope(pending.question, docs, pending.document_ids, []).clarification


async def resume_research(
    run: WorkflowRun, request: WorkflowResumeRequest, user: User, session: AsyncSession,
) -> WorkflowRun:
    if run.status not in {"waiting_approval", "awaiting_clarification", "awaiting_cloud_consent"}:
        raise HTTPException(status_code=409, detail="Research is no longer awaiting input")

    def checkpoint(status_name: str, **changes) -> None:
        entry = {"node": "research_gate", "status": status_name}
        history = [*run.state["history"], entry]
        run.status = status_name
        run.state = {**run.state, **changes, "status": status_name, "history": history}
        session.add(WorkflowCheckpoint(
            workflow_run_id=run.id, sequence=len(history), node_name=entry["node"], state=entry,
        ))

    if run.status == "awaiting_cloud_consent":
        if "approved" not in request.model_fields_set or not request.approved or request.question is not None or request.document_ids is not None:
            raise HTTPException(status_code=422, detail="Choose whether to allow cloud research or continue locally for the saved question")
        pending = ResearchWorkflowInput.model_validate(run.state["input"])
        offered = tuple(run.state.get("offered_providers", ["gemini"]))
        chosen = tuple(dict.fromkeys(request.cloud_providers)) or (
            ("gemini",) if request.allow_cloud and offered == ("gemini",) else ()
        )
        if request.allow_cloud and (not chosen or chosen[0] != offered[0] or set(chosen) - set(offered)):
            raise HTTPException(status_code=422, detail="Authorize the primary provider and any optional fallback explicitly")
        if not request.allow_cloud and chosen:
            raise HTTPException(status_code=422, detail="Provider consent requires cloud approval")
        if request.allow_cloud and chosen[0] != get_settings().llm_provider:
            raise HTTPException(status_code=409, detail="Cloud provider changed. Continue locally or start a new request")
        decision = "cloud" if request.allow_cloud else "local"

        def complete_consent(message):
            checkpoint("completed", cloud_consent=decision, authorized_providers=list(chosen), message_id=str(message.id))

        await execute_chat_turn(
            run.organization_id, run.workspace_id, pending.conversation_id,
            pending.model_copy(update={"allow_cloud": request.allow_cloud, "offer_cloud_consent": False,
                                       "cloud_providers": list(chosen)}),
            user, session, on_answer=complete_consent, consent_decision=decision,
        )
        await session.refresh(run)
        return run

    if "approved" in request.model_fields_set and not request.approved:
        checkpoint("cancelled", approved=False)
        await session.commit()
    else:
        settings = request.model_dump(exclude_none=True, include={"question", "document_ids"})
        pending = ResearchWorkflowInput.model_validate({**run.state["input"], **settings})
        clarification = await research_clarification(
            pending, run.organization_id, run.workspace_id, user, session,
        )
        if clarification or "approved" not in request.model_fields_set:
            checkpoint(
                "awaiting_clarification" if clarification else "waiting_approval",
                clarification=clarification, input=pending.model_dump(mode="json"),
            )
            await session.commit()
        else:
            def complete(message):
                checkpoint("completed", approved=True, clarification=None, message_id=str(message.id),
                           input=pending.model_dump(mode="json"))

            await execute_chat_turn(
                run.organization_id, run.workspace_id, pending.conversation_id,
                pending.model_copy(update={"allow_cloud": pending.mode == "agent" and request.allow_cloud,
                                           "cloud_providers": request.cloud_providers}),
                user, session, on_answer=complete,
            )
    await session.refresh(run)
    return run
