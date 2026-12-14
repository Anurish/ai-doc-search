import json
import logging
from datetime import date
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timing import timed
from app.api.dependencies import get_current_user
from app.api.schemas import DocumentResponse
from app.api.document_access import authorize_document_ids
from app.api.routes.documents import require_workspace_access, resolve_declared_validity
from app.core.database import get_db_session
from app.core.middleware import request_correlation
from app.document_policy import PolicyMetadata
from app.indexing.hybrid import Strategy, query_points
from app.models.documents import Document, DocumentChunk, DocumentStatus
from app.models.identity import User

logger = logging.getLogger("uvicorn.error.documind.retrieval")
router = APIRouter(
    prefix="/organizations/{organization_id}/workspaces/{workspace_id}", tags=["local retrieval"]
)


class Scope(BaseModel):
    document_ids: list[UUID] = Field(max_length=250)


class Search(Scope):
    query: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    strategy: Strategy = "hybrid"
    limit: int = Field(default=10, ge=1, le=25)
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=255)
    as_of: date | None = None
    document_family_id: UUID | None = None


class Section(Scope):
    source_id: UUID
    neighbors: int = Field(default=1, ge=0, le=4)


class Source(BaseModel):
    source_id: UUID
    document_id: UUID
    document_name: str
    page: int | None = Field(ge=1)
    section: str | None = Field(max_length=255)
    text: str
    position: int
    strategy: Strategy | None = None
    rank: int | None = None
    score: float | None = None
    policy_metadata: PolicyMetadata | None = None


def source(document: Document, chunk: DocumentChunk) -> Source:
    return Source(
        source_id=chunk.id, document_id=document.id, document_name=document.original_filename,
        page=chunk.page_number, section=chunk.section_name, text=chunk.content,
        position=chunk.position,
        policy_metadata=PolicyMetadata.model_validate(document.policy_metadata)
        if document.policy_metadata is not None else None,
    )


@timed("permissions")
async def scoped_documents(
    request: Scope, organization: UUID, workspace: UUID, user: User, session: AsyncSession,
) -> dict[UUID, Document]:
    await require_workspace_access(organization, workspace, user, session)
    await authorize_document_ids(
        session, organization, workspace, request.document_ids, owner_id=user.id,
    )
    rows = await session.scalars(select(Document).where(
        Document.id.in_(request.document_ids),
        Document.organization_id == organization,
        Document.workspace_id == workspace,
        Document.uploader_id == user.id,
        Document.status == DocumentStatus.COMPLETED.value,
    ).execution_options(populate_existing=True))
    return {doc.id: doc for doc in await resolve_declared_validity(session, list(rows))}


@timed("temporal_filter")
def filter_document_versions(documents: dict[UUID, Document], request: Search) -> dict[UUID, Document]:
    if request.as_of is None and request.document_family_id is None:
        return documents
    eligible = {}
    for doc_id, document in documents.items():
        metadata = PolicyMetadata.model_validate(document.policy_metadata or {})
        if request.document_family_id is not None and metadata.document_family_id != request.document_family_id:
            continue
        if request.as_of is not None and not metadata.effective_on(request.as_of):
            continue
        eligible[doc_id] = document
    return eligible


@timed("citation_check")
async def validate_citation_sources(
    session: AsyncSession, documents: dict[UUID, Document], sources: list[Source],
) -> None:
    if not sources:
        return
    rows = await session.execute(select(
        DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.page_number,
        DocumentChunk.section_name, DocumentChunk.content,
    ).where(DocumentChunk.id.in_([item.source_id for item in sources]),
            DocumentChunk.document_id.in_(documents)))
    chunks = {row.id: row for row in rows}
    for item in sources:
        chunk = chunks.get(item.source_id)
        if chunk is None or (
            item.document_id, item.page, item.section
        ) != (chunk.document_id, chunk.page_number, chunk.section_name) or not (
            item.document_name == documents[chunk.document_id].original_filename
            and item.text and chunk.content.startswith(item.text)
        ):
            raise HTTPException(status_code=409, detail="Cited evidence changed; submit a new request")
        if item.policy_metadata is not None:
            current = PolicyMetadata.model_validate(documents[chunk.document_id].policy_metadata or {})
            if current.model_dump(exclude={"supersedes_id"}) != item.policy_metadata.model_dump(exclude={"supersedes_id"}):
                raise HTTPException(409, "Cited policy metadata changed; submit a new request")


@router.post("/search", response_model=list[Source])
async def search_documents(
    organization_id: UUID, workspace_id: UUID, request: Search,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> list[Source]:
    documents = await scoped_documents(request, organization_id, workspace_id, user, session)
    return await search_authorized(organization_id, workspace_id, request, user, session, documents)


async def search_authorized(organization_id: UUID, workspace_id: UUID, request: Search,
                            user: User, session: AsyncSession, documents: dict[UUID, Document]) -> list[Source]:
    """Use an already checked initial scope and recheck it after vector search."""
    documents = filter_document_versions(documents, request)
    try:
        ranked = await query_points(
            workspace_id, user.id, list(documents), request.query, request.strategy,
            min(50, request.limit * 2), page=request.page, section=request.section,
        )
    except (httpx.HTTPError, RuntimeError) as exc:
        logger.warning("%s", json.dumps({
            "event": "retrieval_unavailable", "correlation_id": request_correlation.get(),
            "strategy": request.strategy, "error_type": type(exc).__name__,
            "upstream_status": exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None,
        }))
        raise HTTPException(status_code=503, detail="Local search is temporarily unavailable") from exc
    if ranked:
        documents = filter_document_versions(
            await scoped_documents(request, organization_id, workspace_id, user, session), request,
        )
    chunks = {chunk.id: chunk for chunk in await session.scalars(select(DocumentChunk).where(
        DocumentChunk.id.in_([id_ for id_, _ in ranked]),
        DocumentChunk.document_id.in_(documents),
    ))}
    results = []
    seen = set()
    for rank, (id_, score) in enumerate(ranked, 1):
        chunk = chunks.get(id_)
        if chunk is None:
            continue
        key = (chunk.document_id, chunk.page_number, chunk.section_name, chunk.content)
        if key in seen:
            continue
        seen.add(key)
        result = source(documents[chunk.document_id], chunk)
        results.append(result.model_copy(update={
            "strategy": request.strategy, "rank": rank, "score": score,
        }))
        if len(results) == request.limit:
            break
    return results


@router.post("/search/section", response_model=list[Source])
async def read_document_section(
    organization_id: UUID, workspace_id: UUID, request: Section,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> list[Source]:
    return await section_sources(organization_id, workspace_id, request, user, session)


async def section_sources(
    organization_id: UUID, workspace_id: UUID, request: Section,
    user: User, session: AsyncSession, *, include_other_sections: bool = False,
) -> list[Source]:
    documents = await scoped_documents(request, organization_id, workspace_id, user, session)
    anchor = await session.scalar(select(DocumentChunk).where(
        DocumentChunk.id == request.source_id,
        DocumentChunk.document_id.in_(documents),
    ))
    if anchor is None:
        raise HTTPException(status_code=404, detail="Source not found in selected documents")
    query = select(DocumentChunk).where(
        DocumentChunk.document_id == anchor.document_id,
        DocumentChunk.position.between(
            anchor.position - request.neighbors, anchor.position + request.neighbors,
        ),
    )
    if not include_other_sections:
        query = query.where(DocumentChunk.section_name == anchor.section_name)
    neighbors = await session.scalars(query.order_by(DocumentChunk.position))
    return [source(documents[anchor.document_id], chunk) for chunk in neighbors]

@router.post("/search/documents", response_model=list[DocumentResponse])
async def list_documents(
    organization_id: UUID, workspace_id: UUID, request: Scope,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> list[Document]:
    documents = await scoped_documents(request, organization_id, workspace_id, user, session)
    return sorted(documents.values(), key=lambda document: (document.original_filename, document.id))
