from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.api.schemas import ChatRequest, ConversationCreate, ConversationResponse, MessageResponse
from app.core.database import get_db_session
from app.embeddings.providers import LocalEmbeddingProvider
from app.models.conversations import Conversation, Message
from app.models.identity import User
from app.models.platform import AuditLog

router = APIRouter(tags=["conversations"])


@router.get("/research/status")
async def research_status() -> dict[str, bool | list[str]]:
    return {
        "semantic_configured": LocalEmbeddingProvider().enabled,
        "cloud_configured": False,
        "cloud_providers": [],
    }


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    organization_id: UUID,
    workspace_id: UUID,
    request: ConversationCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Conversation:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversation = Conversation(
        organization_id=organization_id,
        workspace_id=workspace_id,
        owner_id=user.id,
        title=request.title,
    )
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
    response_model=list[ConversationResponse],
)
async def list_conversations(
    organization_id: UUID,
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[Conversation]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversations = await session.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == organization_id,
            Conversation.workspace_id == workspace_id,
            Conversation.owner_id == user.id,
        )
        .order_by(Conversation.created_at.desc())
    )
    return list(conversations)


async def require_conversation(
    organization_id: UUID,
    workspace_id: UUID,
    conversation_id: UUID,
    user: User,
    session: AsyncSession,
    *,
    lock: bool = False,
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == organization_id,
        Conversation.workspace_id == workspace_id,
        Conversation.owner_id == user.id,
    )
    conversation = await session.scalar(query.with_for_update() if lock else query)
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return conversation


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
    "{conversation_id}/messages",
    response_model=list[MessageResponse],
)
async def list_messages(
    organization_id: UUID,
    workspace_id: UUID,
    conversation_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[Message]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    await require_conversation(
        organization_id,
        workspace_id,
        conversation_id,
        user,
        session,
    )
    messages = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .options(selectinload(Message.citations))
        .order_by(Message.position.asc())
    )
    history = list(messages)
    audits = await session.scalars(select(AuditLog.details).where(
        AuditLog.organization_id == organization_id,
        AuditLog.workspace_id == workspace_id,
        AuditLog.user_id == user.id,
        AuditLog.resource_id == str(conversation_id),
        AuditLog.action == "chat.answer",
    ))
    by_message = {entry.get("message_id"): entry for entry in audits}
    for message in history:
        metadata = by_message.get(str(message.id))
        if metadata:
            message.research_mode = metadata.get("mode")
            message.cloud_provider = metadata.get("cloud_provider")
            message.research_notice = metadata.get("notice")
            message.research_steps = metadata.get("steps", [])
            message.cloud_requests = metadata.get("cloud_requests")
            message.execution_details = metadata.get("execution_details", [])
    return history


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
    "{conversation_id}/chat",
    response_model=MessageResponse,
)
async def chat(
    organization_id: UUID,
    workspace_id: UUID,
    conversation_id: UUID,
    request: ChatRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Message:
    await require_workspace_access(organization_id, workspace_id, user, session)
    await require_conversation(organization_id, workspace_id, conversation_id, user, session)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Answer generation is unavailable during the research engine rebuild.",
    )
