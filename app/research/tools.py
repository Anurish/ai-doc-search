from datetime import date
from decimal import Decimal, DecimalException
from typing import Literal
from uuid import UUID, uuid5

from fastapi import HTTPException
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.timing import timed
from app.api.routes.retrieval import Scope, Search, Section, filter_document_versions, scoped_documents
from app.api.routes.retrieval import search_documents, section_sources
from app.api.routes.graph import GraphArguments, GraphSearch, graph_search
from app.core.config import get_settings
from app.document_policy import PolicyMetadata
from app.indexing.relationships import parse_entity
from app.models.documents import DocumentChunk, DocumentRelationship


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    document_id: UUID | None = Field(
        default=None, description="Narrow to one already selected document, using its document ID.",
    )
    limit: int = Field(default=5, ge=1, le=10)
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=255)


class ResearchSearch(SearchArguments):
    """Planning fields consumed by the agent before invoking the scoped search."""

    objectives: list[str] = Field(default_factory=list, max_length=3, description=(
        "Additional independent evidence queries, one per missing requirement. "
        "Search the primary objective in query. Omit duplicates."
    ))
    continuation: str | None = Field(default=None, max_length=320, description=(
        "Only for an explicit edit to the preceding scenario, quote the current edit verbatim "
        "to refresh earlier citations and resolve unchanged inputs."
    ))


class SectionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID = Field(description="Chunk source_id returned by search, never a document_id.")
    neighbors: int = Field(default=1, ge=0, le=4)


class TemporalSearchArguments(SearchArguments):
    as_of: date


class VersionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID | None = Field(None, description="Selected document UUID from list_documents.")
    as_of: date | None = Field(None, description="Mark applicability on this date.")
    document_family_id: UUID | None = Field(None, description="Only a known family UUID. Omit for all families.")


class GraphToolArguments(GraphArguments):
    model_config = ConfigDict(extra="forbid")


class EntityArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity: str = Field(min_length=1, max_length=200, pattern=r"\S")
    as_of: date | None = None


class RelatedDocumentArguments(EntityArguments):
    depth: int = Field(default=2, ge=1, le=3)


class InferredRelationshipArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    left: str = Field(min_length=1, max_length=200)
    right: str = Field(min_length=1, max_length=200)
    kind: Literal["REFERENCES", "SUPERSEDES", "REQUIRES", "DEPENDS_ON", "EXCEPTION_TO",
                  "APPLIES_TO", "DEFINED_IN", "AMENDS", "CONTRADICTS"]
    excerpt: str = Field(min_length=1, max_length=600)


class EmptyArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Operand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Decimal = Field(max_digits=20, decimal_places=10, allow_inf_nan=False)
    origin: Literal["source", "user", "calculation", "constant"]
    reference: str = Field(min_length=1, max_length=160)


class CalculationArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["add", "subtract", "multiply", "divide", "min", "max"]
    left: Operand
    right: Operand


def calculate(operation: str, left: Operand, right: Operand) -> str:
    from operator import add, mul, sub, truediv

    operations = {
        "add": add, "subtract": sub, "multiply": mul, "divide": truediv,
        "min": min, "max": max,
    }
    try:
        return format(operations[operation](left.value, right.value), "f")
    except DecimalException as exc:
        raise ValueError("Arithmetic is undefined for these operands") from exc


def build_tools(organization, workspace, user, session, document_ids, *, allow_inference=False, effective_on=None):
    scope = Scope(document_ids=document_ids)
    context = (user, session)

    def search_tool(strategy, description, *, name=None, schema=SearchArguments):
        async def search(document_id=None, **arguments):
            if document_id is not None and document_id not in document_ids:
                return {"error": "Search may only target a document in the current selection"}
            selected = document_ids if document_id is None else [document_id]
            if effective_on is not None:
                if arguments.get("as_of", effective_on) != effective_on:
                    return {"error": "The date must match the approved applicability filter"}
                arguments["as_of"] = effective_on
            request = Search(document_ids=selected, strategy=strategy, **arguments)
            results = await search_documents(organization, workspace, request, *context)
            return [item.model_dump(mode="json", exclude={"policy_metadata": {"supersedes_id"}})
                    for item in results]

        return StructuredTool.from_function(
            coroutine=search, name=name or f"{strategy}_search", description=description,
            args_schema=schema,
        )

    async def read_section(source_id, neighbors=1):
        selected = document_ids
        if effective_on is not None:
            documents = await scoped_documents(scope, organization, workspace, *context)
            selected = list(filter_document_versions(documents, Search(
                document_ids=document_ids, query="Source context", as_of=effective_on,
            )))
        request = Section(document_ids=selected, source_id=source_id, neighbors=neighbors)
        results = await section_sources(
            organization, workspace, request, *context, include_other_sections=True,
        )
        return [item.model_dump(mode="json", exclude={"policy_metadata": {"supersedes_id"}})
                for item in results]

    async def list_selected():
        documents = await scoped_documents(scope, organization, workspace, *context)
        return [
            {"document_id": str(doc.id), "document_name": doc.original_filename,
             **{key: value for key, value in (doc.policy_metadata or {}).items()
                if value and key in {"document_family_id", "version"}}}
            for doc in sorted(documents.values(), key=lambda item: (item.original_filename, item.id))
        ]

    async def get_versions(document_family_id=None, document_id=None, as_of=None):
        if effective_on is not None and as_of not in (None, effective_on):
            return {"error": "Use the approved applicability date", "code": "date_mismatch"}
        day = effective_on or as_of
        documents = await scoped_documents(scope, organization, workspace, *context)
        versioned = [(doc, PolicyMetadata.model_validate(doc.policy_metadata))
                     for doc in documents.values() if doc.policy_metadata is not None]
        if document_id is not None and document_id not in documents:
            return {"error": "Use a selected document_id from list_documents", "code": "outside_selection"}
        versions = [(doc, metadata) for doc, metadata in versioned
                    if (document_family_id is None or metadata.document_family_id == document_family_id)
                    and (document_id is None or doc.id == document_id)]
        if not versions and document_family_id in documents:
            return {"error": "Use document_id for a selected document UUID", "code": "wrong_id_type"}
        versions.sort(key=lambda item: (item[1].valid_from or date.min, item[0].id), reverse=True)
        overlaps = [
            [str(doc.id), str(other.id)]
            for index, (doc, metadata) in enumerate(versions[:25])
            for other, other_metadata in versions[index + 1:25]
            if metadata.document_family_id is not None
            and metadata.document_family_id == other_metadata.document_family_id
            and metadata.overlaps(other_metadata)
        ]
        return {
            "versions": [{"document_id": str(doc.id), "document_name": doc.original_filename,
                          **metadata.model_dump(mode="json", exclude_none=True, exclude={"supersedes_id"}),
                          **({"effective": metadata.effective_on(day)} if day else {}),
                          "supersedes_id": str(metadata.supersedes_id)
                          if metadata.supersedes_id in documents else None}
                         for doc, metadata in versions[:25]],
            "overlapping_versions": overlaps[:25],
            "truncated": len(versions) > 25 or len(overlaps) > 25,
        }

    async def graph_evidence(**arguments):
        if effective_on is not None:
            if arguments.get("as_of") not in (None, effective_on):
                return {"error": "The date must match the approved applicability filter"}
            arguments["as_of"] = effective_on
        result = await graph_search(organization, workspace, GraphSearch(
            document_ids=document_ids, **arguments,
        ), *context)
        if result.ambiguous_entity:
            return {"error": "The selected documents contain multiple matches for this entity"}
        relationships = {}
        for path in result.paths:
            edge = path[-1]
            relationships.setdefault(edge.source.source_id, []).append({
                "left": edge.left, "right": edge.right, "kind": edge.kind,
                "verified": edge.verified, "evidence": edge.excerpt,
                "path_sources": [str(step.source.source_id) for step in path],
                "traversal": ["reverse" if step.reverse else "forward" for step in path],
                "path_steps": [f"{step.left} · {step.kind} · {step.right}" for step in path],
            })
        # Keep the full sources for citation verification. Prioritize connected
        # documents over incidental hybrid seeds when the context is bounded.
        connected = {step.source.document_id for path in result.paths for step in path}
        ordered = sorted(result.sources, key=lambda item: (
            item.document_id not in connected and item.strategy is not None,
            item.source_id not in relationships, item.document_name, item.position,
        ))
        return [{**item.model_dump(mode="json", exclude={"policy_metadata": {"supersedes_id"}}),
                 "relationships": relationships.get(item.source_id, [])[:6]} for item in ordered]

    async def entity_relationships(entity, as_of=None):
        return await graph_evidence(entity=entity, as_of=as_of, depth=1)

    async def propose_relationship(source_id, left, right, kind, excerpt):
        documents = await scoped_documents(scope, organization, workspace, *context)
        if effective_on is not None:
            documents = filter_document_versions(documents, Search(
                document_ids=document_ids, query="Relationship evidence", as_of=effective_on,
            ))
        chunk = await session.scalar(select(DocumentChunk).where(
            DocumentChunk.id == source_id, DocumentChunk.document_id.in_(documents),
        ))
        endpoints = [parse_entity(label) for label in (left, right)]
        if (chunk is None or excerpt not in chunk.content or any(endpoint is None for endpoint in endpoints)):
            return {"error": "Use typed entities and an exact excerpt from a selected source"}
        first, second = endpoints
        if (first[0] == second[0] or any(len(key) > 255 or len(label) > 240 or label.casefold() not in excerpt.casefold()
                                         for key, label in endpoints)):
            return {"error": "Both distinct entity names must appear in the exact excerpt"}
        edge_id = uuid5(chunk.id, repr((first, second, kind, excerpt, "inferred")))
        await session.execute(insert(DocumentRelationship).values(
            id=edge_id, chunk_id=chunk.id, left_key=first[0], right_key=second[0],
            left_label=first[1], right_label=second[1], kind=kind, excerpt=excerpt, verified=False,
        ).on_conflict_do_nothing(index_elements=[DocumentRelationship.id]))
        return {"relationship_id": str(edge_id), "verified": False, "source_id": str(source_id)}

    async def calculator(operation, left, right):
        await scoped_documents(scope, organization, workspace, *context)
        left = Operand.model_validate(left)
        right = Operand.model_validate(right)
        return {
            "operation": operation, "result": calculate(operation, left, right),
            "left": left.model_dump(mode="json"), "right": right.model_dump(mode="json"),
        }

    tools = [
        search_tool("hybrid", "Primary search. Find relevant passages using BGE and BM25 with RRF."),
        search_tool("semantic", "Find passages by meaning, including conceptual paraphrases."),
        search_tool("keyword", "Find passages with exact terminology, identifiers or names."),
        search_tool("hybrid", "Find passages effective on an explicit calendar date. Unknown validity is excluded.",
                    name="temporal_search", schema=TemporalSearchArguments),
        StructuredTool.from_function(
            coroutine=get_versions, name="get_document_versions", args_schema=VersionArguments,
            description="List selected versions with {} or filter by document_id. Metadata is not evidence. Use temporal_search for dated passages.",
        ),
        StructuredTool.from_function(
            coroutine=graph_evidence, name="graph_search", args_schema=GraphToolArguments,
            description="Follow dependencies, exceptions and conflicts up to three hops and read linked pages. "
            "Use a natural query for hybrid discovery, or an exact entity such as 'form: Travel Request'.",
        ),
        StructuredTool.from_function(
            coroutine=graph_evidence, name="get_related_documents", args_schema=RelatedDocumentArguments,
            description="Find related selected documents and the evidence for their connections to an exact entity.",
        ),
        StructuredTool.from_function(
            coroutine=entity_relationships, name="get_entity_relationships", args_schema=EntityArguments,
            description="Read direct relationships and provenance for an exact entity. Only one hop is returned.",
        ),
        StructuredTool.from_function(
            coroutine=read_section, name="read_document_section", args_schema=SectionArguments,
            description="Read a retrieved source and neighboring chunks, including adjacent sections.",
        ),
        StructuredTool.from_function(
            coroutine=list_selected, name="list_documents", args_schema=EmptyArguments,
            description="List selected document names and IDs for narrowing a search via document_id.",
        ),
        StructuredTool.from_function(
            coroutine=calculator, name="calculator", args_schema=CalculationArguments,
            description="Calculate with decimals. For source use source_id. For user quote the exact phrase including units. "
            "For calculation use calculation-1 etc. Constants only 0, 1 or 100.",
        ),
    ]
    if allow_inference and get_settings().research_graph_inference_enabled:
        tools.append(StructuredTool.from_function(
            coroutine=propose_relationship, name="propose_inferred_relationship", args_schema=InferredRelationshipArguments,
            description="Optionally save a tentative entity relationship supported by an exact excerpt from this turn. "
            "An inferred relationship is never verified and cannot establish a policy or advance traversal.",
        ))
    return tools


@timed("tool")
async def invoke_tool(tool: StructuredTool, arguments: dict):
    try:
        return await tool.ainvoke(arguments)
    except HTTPException as exc:
        if exc.status_code in (401, 403):
            raise
        return {"error": str(exc.detail)}
    except ValidationError as exc:
        errors = exc.errors(include_input=False, include_context=False, include_url=False)
        fields = sorted({str(item["loc"][0]) for item in errors if item["loc"]
                         and item["loc"][0] in tool.args_schema.model_fields})
        code = "unexpected_field" if any(item["type"] == "extra_forbidden" for item in errors) else "invalid_argument"
        return {"error": "Use only declared arguments. Check required fields and identifier types.",
                "code": code, "fields": fields}
    except ValueError:
        return {"error": "Invalid tool value", "code": "invalid_value"}
