import logging
from hashlib import sha256
from io import BytesIO
from mimetypes import guess_type
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user
from app.api.routes.organizations import require_org_member
from app.api.schemas import (
    DocumentChunkResponse,
    DocumentResponse,
    ExtractedSectionResponse,
)
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.storage import delete_object, download_object, upload_object
from app.document_policy import PolicyMetadata, extract_policy_metadata
from app.embeddings.providers import LocalEmbeddingProvider
from app.embeddings.service import generate_document_chunks
from app.ingestion.queue import enqueue_document
from app.ingestion.service import index_document_chunks
from app.ingestion.validation import OOXML_MAIN_PARTS, matches_document_format
from app.models.documents import (
    Document,
    DocumentChunk,
    DocumentStatus,
    DocumentVersion,
    ExtractedSection,
    ProcessingJob,
)
from app.models.identity import User, Workspace, WorkspaceMember
from app.api.document_access import authorize_document_ids
from app.indexing.hybrid import delete_chunks, index_chunks
from app.indexing.qdrant import delete_document_points

router = APIRouter(tags=["documents"])

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".csv", ".txt", *OOXML_MAIN_PARTS}


async def require_workspace_access(
    organization_id: UUID,
    workspace_id: UUID,
    user: User,
    session: AsyncSession,
) -> Workspace:
    await require_org_member(organization_id, user, session)
    workspace = await session.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.organization_id == organization_id,
            Workspace.is_active.is_(True),
        )
    )
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")

    membership = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Workspace access denied")
    return workspace


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    organization_id: UUID,
    workspace_id: UUID,
    file: UploadFile,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Document:
    await require_workspace_access(organization_id, workspace_id, user, session)

    filename = PurePosixPath((file.filename or "document").replace("\\", "/")).name
    if len(filename) > 255 or any(ord(character) < 32 or ord(character) == 127 for character in filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="File type not allowed"
        )

    content = await file.read(get_settings().max_upload_bytes + 1)
    if len(content) > get_settings().max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File too large"
        )
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is empty")

    if not await run_in_threadpool(matches_document_format, extension, content):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File content does not match a supported document format",
        )

    checksum = sha256(content).hexdigest()
    scope_hash = sha256(user.id.bytes + workspace_id.bytes + bytes.fromhex(checksum)).digest()
    await session.execute(select(func.pg_advisory_xact_lock(
        int.from_bytes(scope_hash[:8], byteorder="big", signed=True),
    )))
    duplicate = await session.scalar(select(Document.id).where(
        Document.workspace_id == workspace_id,
        Document.uploader_id == user.id,
        Document.sha256 == checksum,
        Document.status != DocumentStatus.FAILED.value,
    ).limit(1))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="This file is already in this workspace")
    document_id = uuid4()
    object_key = (
        f"organizations/{organization_id}/workspaces/{workspace_id}"
        f"/documents/{document_id}/{filename}"
    )
    content_type = guess_type(filename)[0] or "application/octet-stream"

    document = Document(
        id=document_id,
        organization_id=organization_id,
        workspace_id=workspace_id,
        uploader_id=user.id,
        original_filename=filename,
        content_type=content_type,
        byte_size=len(content),
        sha256=checksum,
        status=DocumentStatus.UPLOADED.value,
    )
    session.add(document)
    await session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        object_key=object_key,
        byte_size=len(content),
        sha256=checksum,
    )
    job = ProcessingJob(
        document_id=document.id,
        status="queued",
        attempt=1,
    )
    session.add_all([version, job])

    try:
        await run_in_threadpool(upload_object, object_key, BytesIO(content), content_type)
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    try:
        await run_in_threadpool(enqueue_document, str(document.id))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document uploaded but processing queue unavailable",
        ) from None

    await session.refresh(document)
    return document


async def resolve_declared_validity(session: AsyncSession, documents: list[Document]) -> list[Document]:
    """Recover declarations missed by older ingestion without writing back or overriding edits."""
    candidates = {doc.id: doc for doc in documents if doc.policy_metadata
                  and doc.status == DocumentStatus.COMPLETED.value
                  and doc.policy_metadata.get("valid_from") and not doc.policy_metadata.get("valid_to")
                  and not doc.policy_metadata.get("open_ended") and not doc.policy_metadata.get("verified")}
    if not candidates:
        return documents
    rows = await session.execute(select(
        ExtractedSection.document_id, func.left(ExtractedSection.content, 4096),
    ).join(Document, Document.id == ExtractedSection.document_id).where(
        ExtractedSection.document_id.in_(candidates), ExtractedSection.position == 0,
        select(ProcessingJob.id).where(
            ProcessingJob.document_id == Document.id, ProcessingJob.status == "completed",
            ProcessingJob.updated_at >= Document.updated_at,
        ).exists(),
    ))
    replacements = {}
    for key, header in rows:
        declared = extract_policy_metadata(header)
        doc = candidates[key]
        if declared and declared.open_ended and declared.model_copy(
            update={"open_ended": False},
        ) == PolicyMetadata.model_validate(doc.policy_metadata):
            # Return a detached projection so a later commit cannot mutate the original row.
            copy = Document(**{col.key: getattr(doc, col.key) for col in Document.__table__.columns})
            copy.policy_metadata = declared.model_dump(mode="json")
            replacements[key] = copy
    return [replacements.get(doc.id, doc) for doc in documents]


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents",
    response_model=list[DocumentResponse],
)
async def list_documents(
    organization_id: UUID,
    workspace_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[Document]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    documents = await session.scalars(
        select(Document)
        .where(
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        )
        .order_by(Document.created_at.desc())
    )
    items = await resolve_declared_validity(session, list(documents))
    failed_ids = [item.id for item in items if item.status == DocumentStatus.FAILED.value]
    if failed_ids:
        jobs = await session.scalars(
            select(ProcessingJob).where(ProcessingJob.document_id.in_(failed_ids))
            .order_by(ProcessingJob.attempt.desc())
        )
        errors = {}
        for job in jobs:
            errors.setdefault(job.document_id, job.error)
        for item in items:
            if errors.get(item.id) == "No searchable text was extracted. Scanned PDFs require OCR.":
                item.processing_note = errors[item.id]
    return items


@router.put(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/policy-metadata",
    response_model=DocumentResponse,
)
async def update_policy_metadata(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    metadata: PolicyMetadata,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Document:
    await require_workspace_access(organization_id, workspace_id, user, session)
    await session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    scope = (
        Document.organization_id == organization_id,
        Document.workspace_id == workspace_id,
        Document.uploader_id == user.id,
    )
    document = await session.scalar(select(Document).where(Document.id == document_id, *scope).with_for_update())
    if document is None:
        raise HTTPException(404, "Document not found")
    before = PolicyMetadata.model_validate(document.policy_metadata or {})
    if metadata.document_family_id != before.document_family_id:
        dependent = await session.scalar(select(Document.id).where(
            *scope, Document.policy_metadata["supersedes_id"].as_string() == str(document_id),
        ).limit(1))
        if dependent is not None:
            raise HTTPException(409, "Remove incoming supersession links before changing this document's family")
    predecessor_id = metadata.supersedes_id
    visited = {document_id}
    while predecessor_id is not None:
        if predecessor_id in visited:
            raise HTTPException(422, "Supersession links must be acyclic")
        visited.add(predecessor_id)
        predecessor = await session.scalar(select(Document).where(Document.id == predecessor_id, *scope))
        if predecessor is None:
            raise HTTPException(404, "Superseded document not found")
        previous = PolicyMetadata.model_validate(predecessor.policy_metadata or {})
        if metadata.document_family_id is None or previous.document_family_id != metadata.document_family_id:
            raise HTTPException(422, "Superseded versions must belong to the same document family")
        predecessor_id = previous.supersedes_id
    document.policy_metadata = metadata.model_dump(mode="json")
    document.policy_sync_pending = document.status == DocumentStatus.COMPLETED.value
    await session.commit()
    return document


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}",
)
async def download_document(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    await require_workspace_access(organization_id, workspace_id, user, session)
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        )
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    version = await session.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_number.desc())
    )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document version not found"
        )

    content = download_object(version.object_key)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(
                document.original_filename, safe=""
            ),
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await require_workspace_access(organization_id, workspace_id, user, session)
    await session.scalar(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        ).with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    try:
        await delete_chunks(workspace_id, user.id, document_id)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Search index unavailable for deletion") from exc

    versions = await session.scalars(
        select(DocumentVersion).where(DocumentVersion.document_id == document.id)
    )
    for version in versions:
        await run_in_threadpool(delete_object, version.object_key)

    chunks = await session.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document.id)
    )
    chunk_records = list(chunks)
    dimensions = {
        (chunk.embedding_dimensions, chunk.embedding_model)
        for chunk in chunk_records
        if chunk.embedding_dimensions is not None
    }
    for dimension, model in dimensions:
        try:
            await delete_document_points(dimension, organization_id, workspace_id, document_id)
            if model and model.startswith("local:"):
                await delete_document_points(dimension, organization_id, workspace_id, document_id, model)
        except (httpx.HTTPError, RuntimeError) as exc:
            logger.warning(
                "Vector cleanup unavailable for document %s (%s)", document_id, type(exc).__name__
            )

    dependents = await session.scalars(select(Document).where(
        Document.organization_id == organization_id,
        Document.workspace_id == workspace_id,
        Document.uploader_id == user.id,
        Document.policy_metadata["supersedes_id"].as_string() == str(document_id),
    ).with_for_update())
    for dependent in dependents:
        dependent.policy_metadata = {**dependent.policy_metadata, "supersedes_id": None}
        dependent.policy_sync_pending = dependent.status == DocumentStatus.COMPLETED.value
    await session.delete(document)
    await session.commit()


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/extracted",
    response_model=list[ExtractedSectionResponse],
)
async def list_extracted_sections(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ExtractedSection]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        )
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    sections = await session.scalars(
        select(ExtractedSection)
        .where(ExtractedSection.document_id == document_id)
        .order_by(ExtractedSection.position)
    )
    return list(sections)


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/chunks",
    response_model=list[DocumentChunkResponse],
)
async def generate_chunks(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentChunk]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        )
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    provider = LocalEmbeddingProvider()
    try:
        return await generate_document_chunks(
            session, document_id, provider if provider.enabled else None
        )
    except (httpx.HTTPError, RuntimeError) as exc:
        logger.warning("Embedding unavailable for document %s (%s)", document_id, type(exc).__name__)
        return await generate_document_chunks(session, document_id)


@router.get(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/chunks",
    response_model=list[DocumentChunkResponse],
)
async def list_chunks(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentChunk]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    await authorize_document_ids(session, organization_id, workspace_id, [document_id], owner_id=user.id)
    chunks = await session.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.position)
    )
    return list(chunks)


@router.post(
    "/organizations/{organization_id}/workspaces/{workspace_id}/documents/{document_id}/index",
)
async def index_document(
    organization_id: UUID,
    workspace_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, int]:
    await require_workspace_access(organization_id, workspace_id, user, session)
    document = await session.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.organization_id == organization_id,
            Document.workspace_id == workspace_id,
            Document.uploader_id == user.id,
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    chunks = list(await session.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    ))
    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document chunks not found"
        )
    previous = {
        (chunk.embedding_dimensions, chunk.embedding_model)
        for chunk in chunks if chunk.embedding_dimensions is not None
    }
    try:
        provider = LocalEmbeddingProvider()
        if provider.enabled:
            chunks = await generate_document_chunks(session, document.id, provider, commit=False)
        count = await index_document_chunks(document, chunks)
        await index_chunks(document, chunks)
        await session.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Vector index unavailable"
        ) from exc
    if provider.enabled:
        active = {(chunk.embedding_dimensions, chunk.embedding_model) for chunk in chunks}
        for dimension, model in previous - active:
            try:
                await delete_document_points(
                    dimension, organization_id, workspace_id, document_id,
                    model if model and model.startswith("local:") else None,
                )
            except (httpx.HTTPError, RuntimeError) as exc:
                logger.warning("Old vector cleanup deferred (%s)", type(exc).__name__)
    return {"indexed_chunks": count}
