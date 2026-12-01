from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.api.routes.documents import require_workspace_access
from app.api.schemas import ComparisonRequest, StructuredExtractionRequest
from app.core.database import get_db_session
from app.intelligence.services import compare_document_sections, extract_structured_values
from app.models.documents import Document, ExtractedSection
from app.models.intelligence import DocumentComparison, StructuredExtraction
from app.models.identity import User

router = APIRouter(tags=["multi-document intelligence"])


async def load_authorized_documents(
    document_ids: list[UUID],
    organization_id: UUID,
    workspace_id: UUID,
    session: AsyncSession,
    *,
    owner_id: UUID,
) -> list[Document]:
    documents = await session.scalars(
        select(Document).where(
            Document.id.in_(document_ids),
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == owner_id,
        )
    )
    found = list(documents)
    if len(found) != len(set(document_ids)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more documents were not found in this workspace",
        )
    return found


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/intelligence/compare",
)
async def compare_documents(
    organization_id: UUID,
    workspace_id: UUID,
    request: ComparisonRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    await require_workspace_access(organization_id, workspace_id, user, session)
    documents = await load_authorized_documents(
        request.document_ids,
        organization_id,
        workspace_id,
        session,
        owner_id=user.id,
    )

    document_sections = {}
    for document in documents:
        sections = await session.scalars(
            select(ExtractedSection)
            .where(ExtractedSection.document_id == document.id)
            .order_by(ExtractedSection.position)
        )
        document_sections[str(document.id)] = [
            section.content for section in sections
        ]

    result = compare_document_sections(document_sections)
    record = DocumentComparison(
        organization_id=organization_id,
        workspace_id=workspace_id,
        owner_id=user.id,
        document_ids=[str(document_id) for document_id in request.document_ids],
        result=result,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return {"id": str(record.id), **result}


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/intelligence/extract",
)
async def extract_structured(
    organization_id: UUID,
    workspace_id: UUID,
    request: StructuredExtractionRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    await require_workspace_access(organization_id, workspace_id, user, session)
    documents = await load_authorized_documents(
        request.document_ids,
        organization_id,
        workspace_id,
        session,
        owner_id=user.id,
    )

    evidence_parts = []
    for document in documents:
        sections = await session.scalars(
            select(ExtractedSection)
            .where(ExtractedSection.document_id == document.id)
            .order_by(ExtractedSection.position)
        )
        evidence_parts.extend(
            f"[Document {document.id}] {section.content}"
            for section in sections
        )

    try:
        result = extract_structured_values(request.json_schema, "\n".join(evidence_parts))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    record = StructuredExtraction(
        organization_id=organization_id,
        workspace_id=workspace_id,
        owner_id=user.id,
        document_ids=[str(document_id) for document_id in request.document_ids],
        schema=request.json_schema,
        result=result,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return {"id": str(record.id), "data": result}
