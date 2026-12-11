import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import time
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.api.schemas import ChatRequest
from app.core.sessions import get_session_store, session_operation
from app.models.conversations import ResearchConsent

DEFAULT_CATEGORIES = frozenset({"question", "document_evidence", "earlier_questions"})
APPROVAL_TTL = timedelta(minutes=5)


async def limit_research_requests(user_id: UUID) -> None:
    now = int(time())
    key = f"documind:research:requests:{user_id}:{now // 60}"

    def increment() -> int:
        with get_session_store().pipeline() as transaction:
            transaction.incr(key)
            transaction.expire(key, 120)
            return transaction.execute()[0]

    if await session_operation(increment) > 30:
        raise HTTPException(429, "Research request limit reached", headers={"Retry-After": str(60 - now % 60)})


def submission(request: ChatRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question")
    if len(request.cloud_providers) != 1:
        raise HTTPException(403, "Approve one provider for this request")
    categories = (DEFAULT_CATEGORIES if request.cloud_data_categories is None
                  else request.cloud_data_categories)
    documents = sorted(set(request.document_ids or []))
    if "question" not in categories or (documents and "document_evidence" not in categories):
        raise HTTPException(403, "Approval does not cover the requested data categories")
    provider = request.cloud_providers[0]
    payload = [question, provider, list(map(str, documents))]
    # Retain idempotency for existing submissions using the original disclosure.
    if request.cloud_data_categories is not None:
        payload.append(sorted(categories))
    if request.semantic_memory is not None:
        payload.append({"semantic_memory": request.semantic_memory})
    if request.extract_graph_relationships:
        payload.append({"extract_graph_relationships": True})
    if request.effective_on is not None:
        payload.append({"effective_on": request.effective_on.isoformat()})
    digest = sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()
    return provider, documents, categories, digest


def verify_submission(consent: ResearchConsent, digest: str) -> None:
    if consent.submission_hash != digest:
        raise HTTPException(409, "The request ID belongs to a different submission")


def issue_approval(consent: ResearchConsent) -> None:
    consent.approval_id = uuid4()
    consent.approval_expires_at = datetime.now(UTC) + APPROVAL_TTL


def consume_approval(consent: ResearchConsent, request: ChatRequest) -> None:
    if request.approval_id is None and consent.approval_id is None:
        return  # Fresh explicit inline approval for existing API clients.
    if request.approval_id is None or request.approval_id != consent.approval_id:
        raise HTTPException(403, "Approval does not match this request")
    if consent.approval_expires_at is None or consent.approval_expires_at <= datetime.now(UTC):
        raise HTTPException(403, "Approval expired or was already used")
    consent.approval_expires_at = None
