import re
from dataclasses import dataclass
from unicodedata import normalize
from uuid import uuid5

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.documents import Document, DocumentChunk, DocumentRelationship


GRAPH_INDEX_VERSION = 2
RELATIONSHIPS = {
    "references": "REFERENCES", "supersedes": "SUPERSEDES", "requires": "REQUIRES",
    "depends on": "DEPENDS_ON", "is an exception to": "EXCEPTION_TO", "applies to": "APPLIES_TO",
    "is defined in": "DEFINED_IN", "amends": "AMENDS", "contradicts": "CONTRADICTS",
}
_KINDS = "policy|organization|role|procedure|requirement|form|regulation|section"
_EXPLICIT = re.compile(r"^(.+?)\s+(" + "|".join(RELATIONSHIPS) + r")\s+(.+?)[.]?$", re.IGNORECASE)
_TYPED = re.compile(rf"^({_KINDS})\s*:\s*(.+)$", re.IGNORECASE)
_NAMED = re.compile(rf"^(.+?)\s+({_KINDS})$", re.IGNORECASE)
_REFERENCE = re.compile(r"(?:^|[.!?]\s+)(?:see|refer to)\s+[\"“`]([^\"”`]{1,200})[\"”`]", re.IGNORECASE)
_FILE = re.compile(r"[^/\\]+\.(?:pdf|docx|xlsx|pptx|txt|csv)$", re.IGNORECASE)


def entity_key(kind: str, label: str) -> str:
    return f"{kind.casefold()}:{' '.join(normalize('NFKC', label).casefold().split())}"


def parse_entity(text: str) -> tuple[str, str] | None:
    label = text.strip().strip('"“”`')
    if not label or len(label) > 200:
        return None
    if match := _TYPED.fullmatch(label):
        return entity_key(match[1], match[2]), match[2]
    if _FILE.fullmatch(label):
        return entity_key("document", label), label
    if match := _NAMED.fullmatch(label):
        if all(word[:1].isupper() or word in {"of", "the", "and", "for", "to"}
               for word in match[1].split()):
            return entity_key(match[2], match[1]), label
    return None


@dataclass(frozen=True)
class RelationshipClaim:
    left: tuple[str, str]
    right: tuple[str, str]
    kind: str
    excerpt: str


def explicit_relationships(content: str, filename: str) -> list[RelationshipClaim]:
    result = []
    for line in re.split(r"(?<=[.!?])\s+|\n+", content):
        excerpt = line.strip()
        if not excerpt or len(excerpt) > 600:
            continue
        if match := _EXPLICIT.fullmatch(excerpt):
            left, right = parse_entity(match[1]), parse_entity(match[3])
            if left and right and left[0] != right[0]:
                result.append(RelationshipClaim(left, right, RELATIONSHIPS[match[2].casefold()], excerpt))
        for reference in _REFERENCE.finditer(excerpt):
            target = parse_entity(reference[1])
            if target and target[0] != entity_key("document", filename):
                result.append(RelationshipClaim((entity_key("document", filename), filename[:240]),
                                                target, "REFERENCES", excerpt))
    return result


async def replace_relationships(session: AsyncSession, document: Document, chunks: list[DocumentChunk]) -> None:
    await session.execute(delete(DocumentRelationship).where(DocumentRelationship.verified.is_(True), DocumentRelationship.chunk_id.in_(
        select(DocumentChunk.id).where(DocumentChunk.document_id == document.id),
    )))
    rows = {}
    for chunk in chunks:
        for claim in explicit_relationships(chunk.content, document.original_filename):
            edge_id = uuid5(chunk.id, repr(claim))
            if max(len(claim.left[0]), len(claim.right[0])) > 255:
                continue
            rows[edge_id] = DocumentRelationship(
                id=edge_id, chunk_id=chunk.id, left_key=claim.left[0], right_key=claim.right[0],
                left_label=claim.left[1], right_label=claim.right[1], kind=claim.kind,
                excerpt=claim.excerpt, verified=True,
            )
    session.add_all(rows.values())
    document.graph_index_version = GRAPH_INDEX_VERSION
