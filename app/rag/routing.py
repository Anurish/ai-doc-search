import re
from datetime import timezone
from decimal import Decimal, localcontext
from operator import add, mul, sub, truediv
from pathlib import PurePath
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.documents import Document


QueryKind = Literal["greeting", "general", "arithmetic", "metadata", "document"]

_ARITHMETIC = re.compile(
    r"(?:(?:what is|calculate|compute|solve)\s+)?"
    r"(-?\d{1,12}(?:\.\d{1,8})?)\s*([+\-*/\u00d7\u00f7])\s*(-?\d{1,12}(?:\.\d{1,8})?)",
    re.I,
)
_OPERATIONS = {"+": add, "-": sub, "*": mul, "/": truediv, "\u00d7": mul, "\u00f7": truediv}

_GREETING = re.compile(
    r"^(?:(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|thanks?|thank you)"
    r"\b[\s,]*(?:(?:there|documind)\b)?[\s,!?.\u2013\u2014\U0001f44b\uFE0F]*)+",
    re.IGNORECASE,
)
_SMALL_TALK = re.compile(r"(?:how are you(?: doing)?|how(?:['\u2019]s| is) it going|what(?:['\u2019]s| is) up)", re.I)
_POLITE_PREFIX = re.compile(
    r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?"
    r"(?:tell me\s+|show me\s+|give me\s+)?",
    re.IGNORECASE,
)
CAPABILITY_QUERY = re.compile(
    r"(?:what can you do|what do you do|how can you help(?: me)?|what are you able to do|"
    r"(?:can|do|are) you (?:allowed to )?(?:access|search|read) "
    r"(?:(?:my|all|other|workspace) )?(?:documents|files)(?: outside (?:this|my) workspace)?)",
    re.IGNORECASE,
)
_FILE_TYPE = re.compile(r"\b(pdf|docx|xlsx|csv|pptx)s?\b", re.IGNORECASE)
_FILES = r"(?:uploaded )?(?:(?:pdf|docx|xlsx|csv|pptx)s?(?: files?| documents?)?|documents?|files?)"
_WORKSPACE = r"(?: in (?:this|the|my|our) workspace)?"
_METADATA_QUERIES = {
    "count": re.compile(
        rf"(?:how many|count(?: the)?|(?:what is the )?number of) {_FILES}"
        rf"(?: (?:do we have|are there|(?:are |were )?uploaded))?{_WORKSPACE}",
        re.IGNORECASE,
    ),
    "date": re.compile(
        rf"(?:when (?:was|were) (?:the |my )?{_FILES} uploaded|"
        rf"(?:what (?:is|are) )?(?:the )?upload dates?(?: (?:of|for) (?:the )?{_FILES})?|"
        rf"(?:what (?:is|are) )?(?:the )?{_FILES} upload dates?){_WORKSPACE}",
        re.IGNORECASE,
    ),
    "name": re.compile(
        rf"(?:(?:what (?:is|are) |list )?(?:the )?"
        rf"(?:filenames?|{_FILES} (?:file)?names?|(?:file)?names? (?:of|for) (?:the )?{_FILES})"
        rf"|(?:list|which) (?:the )?{_FILES}(?: (?:are |were )?uploaded)?)"
        rf"{_WORKSPACE}",
        re.IGNORECASE,
    ),
}


def _request_text(question: str) -> str:
    text = " ".join(question.split()).rstrip(".!?")
    text = _GREETING.sub("", text, count=1)
    return _POLITE_PREFIX.sub("", text, count=1).strip()


def _metadata_kind(text: str) -> str | None:
    return next(
        (kind for kind, pattern in _METADATA_QUERIES.items() if pattern.fullmatch(text)),
        None,
    )


def arithmetic_answer(question: str) -> str | None:
    match = _ARITHMETIC.fullmatch(_request_text(question))
    if match is None:
        return None
    left, operation, right = match.groups()
    if operation in {"/", "\u00f7"} and not Decimal(right):
        return "Division by zero is undefined."
    with localcontext() as context:
        context.prec = 40
        value = format(_OPERATIONS[operation](Decimal(left), Decimal(right)), "f")
    return value.rstrip("0").rstrip(".") if "." in value else value


def classify_query(question: str) -> QueryKind:
    text = _request_text(question)
    if not text:
        return "greeting" if _GREETING.match(question.strip()) else "general"
    if _ARITHMETIC.fullmatch(text):
        return "arithmetic"
    if _metadata_kind(text):
        return "metadata"
    if _SMALL_TALK.fullmatch(text):
        return "greeting"
    if CAPABILITY_QUERY.fullmatch(text):
        return "general"
    return "document"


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
    from fastapi import HTTPException, status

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


async def get_document_metadata(
    session: AsyncSession,
    organization_id: UUID,
    workspace_id: UUID,
    document_ids: list[UUID],
    *,
    owner_id: UUID | None = None,
) -> list[Document]:
    query = select(Document).where(
        Document.organization_id == organization_id,
        Document.workspace_id == workspace_id,
    )
    if document_ids:
        query = query.where(Document.id.in_(document_ids))
    if owner_id is not None:
        query = query.where(Document.uploader_id == owner_id)
    query = query.order_by(Document.created_at.desc(), Document.original_filename)
    return list(await session.scalars(query))


def format_document_metadata(question: str, documents: list[Document]) -> str:
    text = _request_text(question)
    file_type = _FILE_TYPE.search(text)
    if file_type:
        extension = file_type.group(1).lower()
        documents = [
            document
            for document in documents
            if PurePath(document.original_filename).suffix.lower() == f".{extension}"
        ]
        plural = f"{extension.upper()} files"
        singular = f"{extension.upper()} file"
    else:
        plural = "documents"
        singular = "document"

    kind = _metadata_kind(text)
    count = len(documents)
    label = singular if count == 1 else plural
    if kind == "count":
        return f"There {'is' if count == 1 else 'are'} {count} {label} in this workspace."
    if not documents:
        return f"No {plural} are available in this workspace."
    if kind == "date":
        lines = [
            f"- {document.original_filename}: "
            f"{document.created_at.astimezone(timezone.utc):%Y-%m-%d %H:%M UTC}"
            for document in documents
        ]
        return "Document upload dates:\n" + "\n".join(lines)

    filenames = sorted(
        (document.original_filename for document in documents), key=str.casefold
    )
    return f"{count} {label} in this workspace: " + ", ".join(filenames)
