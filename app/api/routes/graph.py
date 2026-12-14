from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timing import timed
from app.api.dependencies import get_current_user
from app.api.routes.retrieval import Scope, Search, Source, filter_document_versions, scoped_documents, search_documents, source
from app.core.database import get_db_session
from app.indexing.relationships import entity_key, parse_entity
from app.models.documents import DocumentChunk, DocumentRelationship
from app.models.identity import User

router = APIRouter(prefix="/organizations/{organization_id}/workspaces/{workspace_id}", tags=["graph retrieval"])
MAX_EDGES = 24
MAX_SEEDS = 8


class GraphArguments(BaseModel):
    query: str | None = Field(default=None, min_length=1, max_length=1000, pattern=r"\S")
    entity: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    as_of: date | None = None
    depth: int = Field(default=2, ge=1, le=3)
    include_inferred: bool = False

    @model_validator(mode="after")
    def requires_anchor(self):
        if self.query is None and self.entity is None:
            raise ValueError("A query or entity is required")
        return self


class GraphSearch(Scope, GraphArguments):
    pass


class RelationshipStep(BaseModel):
    id: UUID
    left: str
    right: str
    kind: str
    excerpt: str
    verified: bool
    source: Source


class GraphResult(BaseModel):
    paths: list[list[RelationshipStep]] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    as_of: date | None = None
    ambiguous_entity: bool = False


@router.post("/search/graph", response_model=GraphResult)
@timed("graph")
async def graph_search(
    organization_id: UUID, workspace_id: UUID, request: GraphSearch,
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db_session),
) -> GraphResult:
    search = Search(document_ids=request.document_ids, query=request.query or request.entity,
                    as_of=request.as_of, limit=MAX_SEEDS)
    documents = filter_document_versions(await scoped_documents(
        request, organization_id, workspace_id, user, session,
    ), search)
    result = GraphResult(as_of=request.as_of)
    if not documents:
        return result
    if request.query is not None:
        result.sources = await search_documents(organization_id, workspace_id, search, user, session)
        documents = filter_document_versions(await scoped_documents(
            request, organization_id, workspace_id, user, session,
        ), search)
        result.sources = [item for item in result.sources if item.document_id in documents]

    by_name: dict[str, list[UUID]] = {}
    for document in documents.values():
        by_name.setdefault(entity_key("document", document.original_filename), []).append(document.id)

    if request.entity is not None:
        exact = parse_entity(request.entity)
        anchor = exact[0] if exact else entity_key("document", request.entity)
        if len(by_name.get(anchor, ())) > 1:
            result.ambiguous_entity = True
            return result
        frontier = {anchor: []}
    elif result.sources:
        seed_ids = [item.source_id for item in result.sources]
        seed_edges = await session.scalars(select(DocumentRelationship).where(
            DocumentRelationship.chunk_id.in_(seed_ids), DocumentRelationship.verified.is_(True),
        ).order_by(DocumentRelationship.id).limit(MAX_SEEDS))
        frontier = {edge.left_key: [] for edge in seed_edges}
    else:
        return result

    seen_entities = set(frontier)
    seen_edges = set()
    seen_claims = set()
    seen_sources = {item.source_id for item in result.sources}
    hybrid_sources = set(seen_sources)
    for _ in range(request.depth):
        if not frontier or len(seen_edges) >= MAX_EDGES:
            break
        rows = await session.execute(select(DocumentRelationship, DocumentChunk)
            .join(DocumentChunk, DocumentChunk.id == DocumentRelationship.chunk_id)
            .where(DocumentChunk.document_id.in_(documents), or_(
                DocumentRelationship.left_key.in_(frontier), DocumentRelationship.right_key.in_(frontier),
            ), True if request.include_inferred else DocumentRelationship.verified.is_(True))
            .order_by(DocumentRelationship.verified.desc(), DocumentRelationship.id).limit(MAX_EDGES * 4))
        next_frontier = {}
        for edge, chunk in rows:
            claim = (chunk.document_id, edge.left_key, edge.right_key, edge.kind, edge.excerpt)
            if edge.id in seen_edges or claim in seen_claims or edge.excerpt not in chunk.content:
                continue
            if any(key.startswith("document:") and len(by_name.get(key, ())) != 1
                   for key in (edge.left_key, edge.right_key)):
                continue
            origin, target = (edge.left_key, edge.right_key) if edge.left_key in frontier else (edge.right_key, edge.left_key)
            evidence = source(documents[chunk.document_id], chunk)
            step = RelationshipStep(id=edge.id, left=edge.left_label, right=edge.right_label,
                                    kind=edge.kind, verified=edge.verified, excerpt=edge.excerpt, source=evidence)
            path = [*frontier[origin], step]
            result.paths.append(path)
            seen_edges.add(edge.id)
            seen_claims.add(claim)
            if edge.verified and target not in seen_entities:
                next_frontier[target] = path
                seen_entities.add(target)
            if chunk.id not in seen_sources:
                result.sources.append(evidence)
                seen_sources.add(chunk.id)
            if len(seen_edges) == MAX_EDGES:
                break
        frontier = next_frontier
    current = filter_document_versions(await scoped_documents(
        request, organization_id, workspace_id, user, session,
    ), search)
    result.paths = [path for path in result.paths if all(step.source.document_id in current for step in path)]
    retained_sources = hybrid_sources | {step.source.source_id for path in result.paths for step in path}
    result.sources = [item for item in result.sources
                      if item.document_id in current and item.source_id in retained_sources]
    return result
