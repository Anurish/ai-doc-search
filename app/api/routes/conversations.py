import json
import logging
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from itertools import combinations
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.api.schemas import (
    AutomaticResearchPlan, ChatRequest, ConversationCreate, ConversationResponse, ExecutionTrace,
    MessageResponse, ResearchApprovalResponse,
)
from app.api.routes.retrieval import (
    Scope, Search, Source, filter_document_versions, scoped_documents, search_documents, search_authorized, source, validate_citation_sources,
)
from app.core.timing import timings
from app.document_policy import PolicyMetadata
from app.core.config import get_settings
from app.core.database import get_db_session
from app.embeddings.providers import LocalEmbeddingProvider
from app.models.conversations import Citation, Conversation, Message, ResearchConsent
from app.models.documents import Document, DocumentChunk, DocumentStatus
from app.models.identity import User
from app.models.platform import AuditLog
from app.research.approval import (
    consume_approval, issue_approval, limit_research_requests, submission, verify_submission,
)
from app.research.checkpoints import research_checkpointer
from app.research.graph import calculation_sources, recovered_arithmetic, run_research
from app.research.memory import cited_passages, conversation_context, forget_semantic_memory
from app.research.local_evidence import (
    covers_objectives, recovered_findings, recovery_context, render_local_findings, select_local_evidence,
)
from app.research.provider_policy import PrivateProviderPayload, protect_provider_payload
from app.research.providers import configured_providers, provider_model
from app.research.routing import Recommendation, RouteRequest, choose_provider, permitted, record_attempt, unavailable
from app.research.tools import build_tools
from app.research.temporal import apply_scope, select_versions

logger = logging.getLogger("uvicorn.error.documind.research")
router = APIRouter(tags=["conversations"])
CONVERSATION_PATH = "/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}"


@router.post("/research/route")
async def research_route(request: RouteRequest, user: User = Depends(get_current_user)) -> Recommendation:
    return await choose_provider(get_settings(), request)


@router.get("/research/status")
async def research_status() -> dict[str, bool | list[str]]:
    settings = get_settings()
    providers = [name for name in configured_providers(settings) if permitted(settings, name)]
    blocked = await unavailable(settings, providers)
    providers = [name for name in providers if name not in blocked]
    return {
        "semantic_configured": LocalEmbeddingProvider().enabled,
        "cloud_configured": bool(providers),
        "cloud_providers": providers,
        "semantic_memory_configured": get_settings().research_semantic_memory_enabled,
        "graph_inference_configured": get_settings().research_graph_inference_enabled,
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
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    conversation = await session.scalar(query)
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
    scoped_ids = {item for message in history for item in (message.document_ids or [])}
    available_ids = set(await session.scalars(select(Document.id).where(
        Document.id.in_(scoped_ids), Document.organization_id == organization_id,
        Document.workspace_id == workspace_id, Document.uploader_id == user.id,
        Document.status == DocumentStatus.COMPLETED.value,
    ))) if scoped_ids else set()
    for message in history:
        metadata = by_message.get(str(message.id))
        missing_citations = metadata and metadata.get("sources") is not None and (
            metadata["sources"] != [str(item.chunk_id) for item in message.citations]
        )
        if message.role == "assistant" and (
            set(message.document_ids or []) - available_ids or missing_citations
        ):
            # Keep the conversation timeline while withholding withdrawn evidence and derived text.
            session.expunge(message)
            message.content = "This answer used evidence that is no longer available."
            message.citations = []
            continue
        if metadata:
            attach_metadata(message, metadata)
    return history


def attach_metadata(message: Message, metadata: dict) -> None:
    message.research_mode = metadata.get("mode")
    message.cloud_provider = metadata.get("cloud_provider")
    message.research_notice = metadata.get("notice")
    message.research_steps = metadata.get("steps", [])
    message.cloud_requests = metadata.get("cloud_requests") if message.cloud_provider else None
    message.execution_details = metadata.get("execution_details", [])
    message.execution_trace = metadata.get("execution_trace")
    message.research_result = research_result(metadata.get("completion")) if message.cloud_provider else None


def research_result(completion):
    if completion in ("complete", "partial"):
        return completion
    if completion in ("provider_authentication_failed", "provider_access_denied", "model_unavailable",
                      "rate_limited", "provider_unavailable", "provider_billing_unavailable"):
        return "provider_blocked"
    return "failed"


def verify_cloud_question(question: str) -> None:
    try:
        protect_provider_payload(get_settings(), [question])
    except PrivateProviderPayload as exc:
        raise HTTPException(422, "Credential-bearing content was withheld") from exc


def overlapping_policy_sources(sources: list[Source]) -> bool:
    policies = {item.document_id: item.policy_metadata for item in sources if item.policy_metadata}
    return any(left.document_family_id is not None and left.document_family_id == right.document_family_id
               and left.overlaps(right) for left, right in combinations(policies.values(), 2))


@router.post(CONVERSATION_PATH + "/research-approval", response_model=ResearchApprovalResponse)
async def prepare_research(
    organization_id: UUID, workspace_id: UUID, conversation_id: UUID, request: ChatRequest,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> ResearchApprovalResponse:
    if request.mode != "agent" or request.request_id is None or request.approval_id is not None:
        raise HTTPException(422, "A research request ID is required to prepare approval")
    apply_scope(request)
    provider, document_ids, categories, digest = submission(request)
    verify_cloud_question(request.question)
    if provider not in configured_providers(get_settings()) or not permitted(get_settings(), provider):
        raise HTTPException(503, "The selected provider is unavailable")
    await limit_research_requests(user.id)
    documents = await scoped_documents(Scope(document_ids=document_ids), organization_id,
                                       workspace_id, user, session)
    if set(documents) != set(document_ids):
        raise HTTPException(403, "Selected document scope changed")
    conversation = await require_conversation(
        organization_id, workspace_id, conversation_id, user, session, lock=True,
    )
    consent = await session.get(ResearchConsent, (conversation.id, request.request_id))
    if consent is None:
        consent = ResearchConsent(conversation_id=conversation.id, request_id=request.request_id,
                                  provider=provider, document_ids=document_ids, submission_hash=digest)
        session.add(consent)
    verify_submission(consent, digest)
    issue_approval(consent)
    await session.commit()
    return ResearchApprovalResponse(
        approval_id=consent.approval_id, expires_at=consent.approval_expires_at, provider=provider,
        document_ids=document_ids, data_categories=sorted(categories),
    )


@router.post(CONVERSATION_PATH + "/research-plan", response_model=AutomaticResearchPlan)
async def plan_automatic_research(
    organization_id: UUID, workspace_id: UUID, conversation_id: UUID, request: ChatRequest,
    http_request: Request, user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AutomaticResearchPlan:
    temporal = apply_scope(request)
    if request.mode != "auto" or request.request_id is None or request.approval_id is not None:
        raise HTTPException(422, "An automatic research plan requires a fresh request ID")
    await require_workspace_access(organization_id, workspace_id, user, session)
    await require_conversation(organization_id, workspace_id, conversation_id, user, session)
    scope = Scope(document_ids=request.document_ids or [])
    documents = await scoped_documents(scope, organization_id, workspace_id, user, session)
    if set(documents) != set(scope.document_ids):
        raise HTTPException(403, "Selected document scope changed")
    documents = await select_versions(session, documents, temporal, request.question)
    retrieved = await search_authorized(
        organization_id, workspace_id,
        Search(document_ids=list(documents), query=request.question[:1000], strategy="hybrid", limit=request.limit,
               as_of=request.effective_on),
        user, session, documents,
    ) if scope.document_ids else []
    from app.indexing.hybrid import BGE
    local = await select_local_evidence(
        request.question, retrieved, LocalEmbeddingProvider(model_name=BGE, scope=(workspace_id, user.id)), comparison=temporal.comparison,
    )
    overlap = temporal.day is not None and overlapping_policy_sources(retrieved)
    sufficient = not overlap and covers_objectives(request.question, local, temporal, documents)
    logger.info("%s", json.dumps({
        "correlation_id": http_request.state.correlation_id,
        "event": "automatic_local_plan", "retrieval": "hybrid",
        "retrieved": len(retrieved), "focused_findings": len(local.findings),
        "embedding_ranked": local.embedding_used, "evidence_sufficient": sufficient,
    }))
    approval = None
    providers = [name for name in configured_providers(get_settings()) if permitted(get_settings(), name)]
    if not sufficient and request.routing_preference and not request.cloud_providers:
        route = await choose_provider(get_settings(), RouteRequest(
            preference=request.routing_preference, graph=request.extract_graph_relationships,
        ))
        if route.provider:
            request = request.model_copy(update={"cloud_providers": [route.provider]})
    if not sufficient and len(request.cloud_providers) == 1 and request.cloud_providers[0] in providers:
        agent_request = request.model_copy(update={
            "mode": "agent", "allow_cloud": True,
            "cloud_data_categories": request.cloud_data_categories or {
                "question", "document_evidence", "earlier_questions",
            },
        })
        approval = await prepare_research(
            organization_id, workspace_id, conversation_id, agent_request, user, session,
        )
    return AutomaticResearchPlan(
        sufficient=sufficient,
        source_ids=list(dict.fromkeys(item.source_id for item in retrieved)),
        approval=approval,
    )
@router.delete(CONVERSATION_PATH + "/research-approval/{request_id}", status_code=204)
async def decline_research(
    organization_id: UUID, workspace_id: UUID, conversation_id: UUID, request_id: UUID,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> None:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversation = await require_conversation(
        organization_id, workspace_id, conversation_id, user, session, lock=True,
    )
    consent = await session.get(ResearchConsent, (conversation.id, request_id))
    if consent is not None and consent.approval_id is not None:
        consent.approval_expires_at = None
        await session.commit()


@router.delete(CONVERSATION_PATH, status_code=204)
async def delete_conversation(
    organization_id: UUID, workspace_id: UUID, conversation_id: UUID,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> None:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversation = await require_conversation(
        organization_id, workspace_id, conversation_id, user, session, lock=True,
    )
    await forget_semantic_memory(session, conversation, get_settings())
    prefix = f"{user.id}:{workspace_id}:{conversation_id}:"
    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
        if await session.scalar(text("SELECT to_regclass(:name) IS NOT NULL"), {"name": table}):
            await session.execute(text(f"DELETE FROM {table} WHERE starts_with(thread_id, :prefix)"),
                                  {"prefix": prefix})
    await session.execute(delete(AuditLog).where(
        AuditLog.organization_id == organization_id, AuditLog.workspace_id == workspace_id,
        AuditLog.user_id == user.id, AuditLog.resource_type == "conversation",
        AuditLog.resource_id == str(conversation_id),
    ))
    await session.delete(conversation)
    await session.commit()


@router.delete(
    "/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/memory",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def forget_memory(
    organization_id: UUID, workspace_id: UUID, conversation_id: UUID,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> None:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversation = await require_conversation(
        organization_id, workspace_id, conversation_id, user, session, lock=True,
    )
    conversation.memory_after = await session.scalar(
        select(func.max(Message.position)).where(Message.conversation_id == conversation_id),
    )
    await forget_semantic_memory(session, conversation, get_settings())
    await session.commit()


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
    http_request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Message:
    await require_workspace_access(organization_id, workspace_id, user, session)
    conversation = await require_conversation(organization_id, workspace_id, conversation_id, user, session)
    temporal = apply_scope(request)
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Enter a question")
    scope = Scope(document_ids=request.document_ids or [])
    date_filter = Search(document_ids=scope.document_ids, query=question[:1000], as_of=request.effective_on)
    if temporal.comparison or temporal.today or temporal.day:
        original = await scoped_documents(scope, organization_id, workspace_id, user, session)
        if set(original) != set(scope.document_ids):
            raise HTTPException(403, "Selected document scope changed")
        eligible = await select_versions(session, original, temporal, question)
        date_filter.document_ids = list(eligible)
    settings = get_settings()
    provider = None
    model_name = None
    notice = None
    details = []
    calls = 0
    completion = "complete"
    local_request_digest = None
    correlation_id = http_request.state.correlation_id
    history = ()
    semantic_lookup = False
    checkpoint = "unused"
    observed = {"events": [], "corrective_attempts": 0, "calculations": 0, "usage_reports": 0}

    def trace_event(event):
        logger.info("%s", json.dumps({"correlation_id": correlation_id, **event}))

    def record_semantic_lookup():
        nonlocal semantic_lookup
        semantic_lookup = True
    consent = None

    async def authorize():
        documents = await scoped_documents(scope, organization_id, workspace_id, user, session)
        if set(documents) != set(scope.document_ids):
            raise HTTPException(status_code=403, detail="Selected document scope changed")
        if provider and provider not in configured_providers(get_settings()):
            raise HTTPException(status_code=403, detail="Cloud permission is unavailable")
        if temporal.comparison or temporal.today or temporal.day:
            eligible = await select_versions(session, documents, temporal, question)
            if set(eligible) != set(date_filter.document_ids):
                raise HTTPException(409, "Policy scope changed. Submit again.")
            return eligible
        return documents

    async def planned_sources() -> list[Source]:
        authorized_documents = filter_document_versions(await authorize(), date_filter)
        chunk_rows = await session.scalars(select(DocumentChunk).where(
            DocumentChunk.id.in_(request.planned_source_ids),
            DocumentChunk.document_id.in_(authorized_documents),
        )) if request.planned_source_ids else []
        chunks = {chunk.id: chunk for chunk in chunk_rows}
        if set(chunks) != set(request.planned_source_ids):
            raise HTTPException(403, "Planned evidence is outside the selected document scope")
        return [
            source(authorized_documents[chunks[key].document_id], chunks[key])
            for key in dict.fromkeys(request.planned_source_ids)
        ]

    async def replay(message_id, audit):
        message = await session.scalar(select(Message).options(selectinload(Message.citations)).where(
            Message.id == message_id, Message.conversation_id == conversation_id,
        ))
        if message is None or (audit and audit.get("sources", []) != [
            str(item.chunk_id) for item in message.citations
        ]):
            raise HTTPException(409, "Cited evidence changed; submit a new request")
        documents = await authorize()
        documents = filter_document_versions(documents, date_filter)
        await validate_citation_sources(session, documents, [
            Source(source_id=item.chunk_id, document_id=item.document_id,
                   document_name=item.document_name or "",
                   page=item.page_number, section=item.section_name, text=item.excerpt, position=0)
            for item in message.citations
        ])
        if audit:
            attach_metadata(message, audit)
        message.replayed = True
        trace_event({"event": "committed_replay", "original_correlation_id":
                     audit.get("correlation_id") if audit else None})
        return message

    answer_audits = select(AuditLog.details).where(
        AuditLog.organization_id == organization_id, AuditLog.workspace_id == workspace_id,
        AuditLog.user_id == user.id, AuditLog.resource_id == str(conversation_id),
        AuditLog.action == "chat.answer",
    )

    if request.mode == "agent":
        mode = "agent"
        if not request.allow_cloud:
            raise HTTPException(status_code=403, detail="Approve one provider for this request")
        if request.cloud_data_categories is not None and request.approval_id is None:
            raise HTTPException(403, "Prepare an approval for these data categories")
        verify_cloud_question(question)
        provider, document_ids, categories, submission_hash = submission(request)
        if provider not in configured_providers(settings) or not permitted(settings, provider):
            raise HTTPException(status_code=503, detail="The selected provider is unavailable")
        await limit_research_requests(user.id)
        await authorize()
        request_id = request.request_id or uuid4()
        conversation = await require_conversation(
            organization_id, workspace_id, conversation_id, user, session, lock=True,
        )
        consent = await session.get(ResearchConsent, (conversation.id, request_id))
        if consent is None:
            if request.approval_id is not None:
                raise HTTPException(403, "Approval does not match this request")
            session.add(ResearchConsent(
                conversation_id=conversation.id, request_id=request_id, provider=provider,
                document_ids=document_ids, submission_hash=submission_hash,
            ))
            await session.commit()
            conversation = await require_conversation(
                organization_id, workspace_id, conversation_id, user, session, lock=True,
            )
            consent = await session.get(ResearchConsent, (conversation.id, request_id), populate_existing=True)
        verify_submission(consent, submission_hash)
        consume_approval(consent, request)
        if consent.message_id:
            audit = await session.scalar(answer_audits.where(
                AuditLog.details["message_id"].as_string() == str(consent.message_id),
            ))
            message = await replay(consent.message_id, audit)
            if request.approval_id is not None:
                await session.commit()
            return message
        if provider in await unavailable(settings, [provider]):
            raise HTTPException(503, "This provider is unavailable. Select another provider and approve a new request.")
        await authorize()
        if request.approval_id is not None:
            # Consume before any external side effect, including across an application crash.
            await session.commit()
            conversation = await require_conversation(
                organization_id, workspace_id, conversation_id, user, session, lock=True,
            )
            consent = await session.get(ResearchConsent, (conversation.id, request_id), populate_existing=True)
            if consent.approval_id != request.approval_id or consent.message_id is not None:
                raise HTTPException(409, "A newer approval or result exists for this request")
            await authorize()
        if "earlier_questions" in categories:
            history = await conversation_context(
                session, conversation, document_ids, question, settings,
                use_semantic=request.semantic_memory is not False,
                on_semantic_lookup=record_semantic_lookup,
            )
        tools = build_tools(organization_id, workspace_id, user, session, date_filter.document_ids,
                            allow_inference=request.extract_graph_relationships, effective_on=request.effective_on)
        prefix = f"{user.id}:{workspace_id}:{conversation_id}:{request_id}:"
        previous_checkpoint = await session.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM checkpoints WHERE starts_with(thread_id, :prefix))"
        ), {"prefix": prefix})
        checkpoint = "clean_restart" if previous_checkpoint else "enabled"
        thread_id = prefix + str(uuid4())
        model = provider_model(settings, provider)
        final_model = (
            model.bind(response_format={"type": "json_object"})
            if provider in ("groq", "openai")
            else model.bind(response_mime_type="application/json")
        )
        async def refresh_citations():
            return await cited_passages(session, conversation, document_ids, await authorize(), temporal)

        async with research_checkpointer(settings) as checkpointer:
            result = await run_research(
                question, model, tools, authorize, settings, effective_on=request.effective_on,
                json_actions=provider in settings.research_json_providers.split(","),
                checkpointer=checkpointer, thread_id=thread_id, final_model=final_model,
                history=history, refresh_citations=refresh_citations if history else None,
                provider_observer=lambda *args: record_attempt(settings, provider, *args),
                trace_event=lambda event: trace_event({"event": "research_step", **event}),
            )
        answer = result["answer"]
        evidence = result["evidence"]
        details = result["details"]
        calls = result["provider_calls"]
        observed.update(result.get("observed", {}))
        model_identifiers = observed.get("model_identifiers", [])
        model_name = model_identifiers[-1] if model_identifiers else None
        completion = result["status"]
        claims = answer.claims if answer else []
        claim_sources = [dict.fromkeys([
            *(str(source_id) for source_id in claim.source_ids),
            *(str(condition.source_id) for condition in claim.conditions),
            *calculation_sources(claim.calculation_ids, result["calculations"]),
        ]) for claim in claims]
        source_ids = dict.fromkeys(item for group in claim_sources for item in group)
        if completion not in ("complete", "partial"):
            source_ids.update(dict.fromkeys(evidence))
        sources = [Source.model_validate(evidence[source_id]) for source_id in source_ids]
        citation_numbers = {source_id: i for i, source_id in enumerate(source_ids, 1)}
        paragraphs = []
        shown_conditions = set()
        for claim, group in zip(claims, claim_sources, strict=True):
            citations = " ".join(f"[{citation_numbers[source_id]}]" for source_id in group)
            label = "" if claim.kind == "document" else f"**{claim.kind.title()}** "
            if claim.kind != "limit":
                paragraphs.append(f"{label}{claim.text} {citations}".strip())
            for condition in claim.conditions:
                key = (condition.source_id, condition.quote, condition.applicability)
                if key in shown_conditions:
                    continue
                shown_conditions.add(key)
                index = citation_numbers[str(condition.source_id)]
                heading = "Source limit" if claim.kind == "limit" else f"Condition ({condition.applicability})"
                quote = condition.quote.translate(str.maketrans("[]", "［］"))
                paragraphs.append(f'**{heading}** "{quote}" [{index}]')
        if answer and answer.limitations:
            paragraphs.extend(f"**Limitation** {item}" for item in answer.limitations)
        if scope.document_ids and not claims and completion in ("partial", "complete"):
            completion = "partial"
        if completion == "partial":
            notice = "Some findings could not be verified from the selected evidence."
        elif completion != "complete":
            notice = "Agentic research could not be completed. " + completion.replace("_", " ").capitalize() + "."
        if completion not in ("complete", "partial") or (completion == "partial" and not claims):
            context, linked = recovery_context(
                question, result.get("retrieval_queries", ()), history,
                continuation=any(e["label"] == "refresh_citations" and e["status"] == "executed"
                                 for e in observed["events"]),
            )
            merged = {item.source_id: item for item in map(Source.model_validate, evidence.values())}
            if request.planned_source_ids:
                for item in await planned_sources():
                    merged.setdefault(item.source_id, item)
            if not merged and date_filter.document_ids:
                retrieved = await search_documents(
                    organization_id, workspace_id,
                    date_filter.model_copy(update={"query": context[:1000], "limit": 5}),
                    user, session,
                )
                merged.update((item.source_id, item) for item in retrieved)
                evidence_event = {"label": "hybrid_search", "status": "executed",
                                  "retrieved": len(retrieved), "discovered": len(retrieved)}
                observed["events"].append(evidence_event)
                trace_event(evidence_event)
            if linked and history:
                for row in await refresh_citations():
                    item = Source.model_validate(row)
                    merged.setdefault(item.source_id, item)

            # Validate the union before extracting any text or rendering operands.
            # The commit boundary repeats this check for the final citation set.
            current = filter_document_versions(await authorize(), date_filter)
            allowed = {key for key, doc in current.items()
                       if temporal.allows_recovery(PolicyMetadata.model_validate(doc.policy_metadata or {}))}
            fallback_sources = [item for item in merged.values() if item.document_id in allowed]
            await validate_citation_sources(session, current, fallback_sources)
            calculations = result["calculations"]
            required = set(calculation_sources(calculations, calculations))
            if evidence or linked or calculations:
                local_evidence = recovered_findings(context, fallback_sources, set(evidence), required)
            else:
                from app.indexing.hybrid import BGE
                local_evidence = await select_local_evidence(
                    context, fallback_sources, LocalEmbeddingProvider(model_name=BGE, scope=(workspace_id, user.id)),
                    comparison=temporal.comparison,
                )
            sources = local_evidence.sources
            paragraphs = []
            if local_evidence.findings:
                description = ("Relevant local evidence is shown without synthesis."
                               if any(f.score for f in local_evidence.findings)
                               else "Retrieved passages are shown without synthesis. Relevance is unconfirmed.")
                notice = " ".join(filter(None, [notice, description]))
                paragraphs.append(render_local_findings(local_evidence, effective_on=temporal.day))
            elif fallback_sources:
                notice = " ".join(filter(None, [notice, "Retrieved passages could not establish a relevant finding."]))
            else:
                notice = " ".join(filter(None, [notice, "No eligible passages were retrieved."]))
            arithmetic = recovered_arithmetic(calculations, sources)
            if arithmetic:
                paragraphs.append(arithmetic)
            compression_event = {
                "label": "local_evidence_compression", "status": "executed",
                "findings": len(local_evidence.findings), "embedding_ranked": local_evidence.embedding_used,
                "sufficient": local_evidence.sufficient,
            }
            observed["events"].append(compression_event)
            trace_event({"event": "research_step", **compression_event})
            content = "\n\n".join(paragraphs) or "The selected documents did not establish this answer."
            mode = "agent"
        else:
            content = "\n\n".join(paragraphs) or "The selected evidence did not establish an answer."
    else:
        mode = "semantic" if request.mode == "semantic" else "basic"
        if request.request_id is not None:
            local_submission = [
                question, mode, sorted(set(map(str, scope.document_ids))), request.limit,
                sorted(map(str, request.planned_source_ids or [])), request.automatic_fallback,
            ]
            if request.effective_on is not None:
                local_submission.append({"effective_on": request.effective_on.isoformat()})
            local_request_digest = sha256(json.dumps(local_submission).encode()).hexdigest()
            await require_conversation(
                organization_id, workspace_id, conversation_id, user, session, lock=True,
            )
            audit = await session.scalar(answer_audits.where(
                AuditLog.details["local_request_id"].as_string() == str(request.request_id),
            ))
            if audit:
                if audit["local_request_digest"] != local_request_digest:
                    raise HTTPException(409, "The request ID belongs to a different submission")
                return await replay(UUID(audit["message_id"]), audit)
        if request.planned_source_ids is not None:
            retrieved_sources = await planned_sources()
        else:
            retrieved_sources = await search_documents(
                organization_id, workspace_id,
                date_filter.model_copy(update={"strategy": "semantic" if mode == "semantic" else "hybrid",
                                               "limit": request.limit}),
                user, session,
            ) if scope.document_ids else []
        from app.indexing.hybrid import BGE
        local_evidence = await select_local_evidence(
            question, retrieved_sources, LocalEmbeddingProvider(model_name=BGE, scope=(workspace_id, user.id)), comparison=temporal.comparison,
        )
        sources = local_evidence.sources
        if not covers_objectives(question, local_evidence, temporal, date_filter.document_ids):
            from dataclasses import replace
            local_evidence = replace(local_evidence, sufficient=False)
        content = render_local_findings(local_evidence, effective_on=temporal.day)
        if request.automatic_fallback == "user_declined":
            notice = "Cloud research was declined. Showing only relevant local evidence."
            completion = "partial"
        elif request.automatic_fallback == "approval_expired":
            notice = "Cloud approval expired. Showing only relevant local evidence."
            completion = "partial"
        elif request.automatic_fallback == "provider_unavailable":
            notice = "Automatic Agentic Research is unavailable. Showing relevant local evidence without synthesis."
            completion = "partial"
        elif not local_evidence.sufficient:
            notice = "The selected documents do not establish a complete answer."
            completion = "partial"
        else:
            completion = "complete"
        if request.effective_on is not None and overlapping_policy_sources(retrieved_sources):
            overlap_notice = "Selected policy versions overlap on this date. Their provisions may require comparison."
            notice = f"{notice} {overlap_notice}" if notice else overlap_notice
            completion = "partial"
        strategy = "semantic" if mode == "semantic" else "hybrid"
        if scope.document_ids:
            event = {"label": strategy + "_search", "status": "executed",
                     "retrieved": len(retrieved_sources), "discovered": len(retrieved_sources)}
            observed["events"].append(event)
            trace_event({"event": "research_step", **event})
            if request.effective_on is not None:
                event["effective_on"] = request.effective_on.isoformat()
                event["policy_versions"] = list(dict.fromkeys(
                    item.policy_metadata.version for item in retrieved_sources
                    if item.policy_metadata is not None and item.policy_metadata.version is not None
                ))[:10]
        compression_event = {
            "label": "local_evidence_compression", "status": "executed",
            "findings": len(local_evidence.findings), "embedding_ranked": local_evidence.embedding_used,
            "sufficient": local_evidence.sufficient,
        }
        observed["events"].append(compression_event)
        trace_event({"event": "research_step", **compression_event})

    conversation = await require_conversation(
        organization_id, workspace_id, conversation_id, user, session, lock=True,
    )
    if provider or sources:
        documents = filter_document_versions(await authorize(), date_filter)
        await validate_citation_sources(session, documents, sources)
    previous = await session.scalar(
        select(func.max(Message.position)).where(Message.conversation_id == conversation_id)
    )
    position = 0 if previous is None else previous + 1
    if position == 0 and conversation.title == "New document conversation":
        title = " ".join(question.split())
        conversation.title = title if len(title) <= 76 else title[:75].rstrip() + "…"
    user_message = Message(
        conversation_id=conversation_id, role="user", content=question, position=position,
        document_ids=scope.document_ids, citations=[],
        research_outcome=completion if provider else None,
    )
    if temporal.day and not sources and not provider:
        notice = " ".join(filter(None, [notice, "No applicable evidence established for this date. Unknown validity is excluded."]))
        completion = "partial"
    if temporal.warning:
        notice = " ".join(filter(None, [temporal.warning, notice]))
    cited_at = datetime.now(UTC)
    message = Message(
        id=uuid4(), conversation_id=conversation_id, role="assistant", content=content,
        position=position + 1, document_ids=scope.document_ids,
        citations=[
            Citation(document_id=source.document_id, chunk_id=source.source_id,
                     document_name=source.document_name, page_number=source.page,
                     section_name=source.section, excerpt=source.text,
                     created_at=cited_at + timedelta(microseconds=index))
            for index, source in enumerate(sources)
        ],
    )
    session.add_all([user_message, message])
    if consent is not None:
        await session.flush()
        consent.message_id = message.id
    events = observed["events"]
    events.append({"label": "document_filters", "status": "applied",
                   "effective_on": temporal.day.isoformat() if temporal.day else None,
                   "detail": f"{len(scope.document_ids)} selected · {temporal.reason}"})
    outcome = research_result(completion)
    trace = ExecutionTrace(
        correlation_id=correlation_id, mode=mode, provider=provider, model=model_name,
        status="blocked" if outcome == "provider_blocked" else outcome,
        outcome=completion, provider_calls=calls,
        reported_tokens=observed.get("reported_tokens") if observed["usage_reports"] else None,
        usage_reports=observed["usage_reports"],
        stage_ms=timings(), latency_ms=round((monotonic() - http_request.state.started) * 1000),
        retrieval=list(dict.fromkeys(
            event["label"].removesuffix("_search") for event in events
            if event["label"] in {"hybrid_search", "semantic_search", "keyword_search", "temporal_search", "graph_search"}
            and event["status"] != "skipped"
        )),
        retrieved=sum(event.get("retrieved", 0) for event in events),
        discovered=sum(event.get("discovered", 0) for event in events),
        corrective_attempts=observed["corrective_attempts"], calculations=observed["calculations"],
        recent_questions=sum(note["type"] == "recent question" for note in history),
        episodic_questions=sum(note["type"] == "earlier research topic" for note in history),
        semantic_lookup=semantic_lookup, checkpoint=checkpoint,
        citations="verified" if sources else "none", events=events,
    )
    summary = trace.model_dump(mode="json", exclude={"events"})
    session.add(AuditLog(
        organization_id=organization_id, workspace_id=workspace_id, user_id=user.id,
        action="chat.answer", resource_type="conversation", resource_id=str(conversation_id),
        details={
            "message_id": str(message.id), "correlation_id": correlation_id, "mode": mode,
            "cloud_provider": provider, "model": model_name, "cloud_requests": calls,
            "data_categories": sorted(categories) if provider else [],
            "scope": [str(item) for item in scope.document_ids],
            "sources": [str(item.source_id) for item in sources],
            "notice": notice, "execution_details": details, "completion": completion,
            "execution_trace": trace.model_dump(mode="json"),
            **({"local_request_id": str(request.request_id), "local_request_digest": local_request_digest}
               if local_request_digest else {}),
        },
    ))
    await session.commit()
    trace_event({"event": "research_completed", **summary})
    message.execution_trace = trace
    message.research_mode = mode
    message.cloud_provider = provider
    message.cloud_requests = calls if provider else None
    message.research_notice = notice
    message.research_result = research_result(completion) if provider else None
    message.execution_details = details
    return message
