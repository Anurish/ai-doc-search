from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.documents import Document


async def authorize_document_ids(
    session: AsyncSession,
    organization_id: UUID,
    workspace_id: UUID,
    document_ids: list[UUID],
    *,
    owner_id: UUID,
) -> None:
    if not document_ids:
        return

    result = await session.scalars(
        select(Document.id).where(
            Document.id.in_(document_ids),
            Document.uploader_id == owner_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
        )
    )
    found = set(result)
    requested = set(document_ids)
    if found != requested:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more documents were not found in this workspace",
        )
