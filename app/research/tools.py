from datetime import date
from decimal import Decimal, DecimalException
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.routes.retrieval import Scope, Search, Section, scoped_documents
from app.api.routes.retrieval import search_documents, section_sources
from app.document_policy import PolicyMetadata


class SearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    document_id: UUID | None = Field(
        default=None, description="Narrow to one already selected document, using its document ID.",
    )
    limit: int = Field(default=5, ge=1, le=10)
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=255)


class SectionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    neighbors: int = Field(default=1, ge=0, le=4)


class TemporalSearchArguments(SearchArguments):
    as_of: date


class VersionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_family_id: UUID | None = None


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


def build_tools(organization, workspace, user, session, document_ids):
    scope = Scope(document_ids=document_ids)
    context = (user, session)

    def search_tool(strategy, description, *, name=None, schema=SearchArguments):
        async def search(document_id=None, **arguments):
            if document_id is not None and document_id not in document_ids:
                return {"error": "Search may only target a document in the current selection"}
            selected = document_ids if document_id is None else [document_id]
            request = Search(document_ids=selected, strategy=strategy, **arguments)
            results = await search_documents(organization, workspace, request, *context)
            return [item.model_dump(mode="json", exclude={"policy_metadata": {"supersedes_id"}})
                    for item in results]

        return StructuredTool.from_function(
            coroutine=search, name=name or f"{strategy}_search", description=description,
            args_schema=schema,
        )

    async def read_section(source_id, neighbors=1):
        request = Section(document_ids=document_ids, source_id=source_id, neighbors=neighbors)
        results = await section_sources(
            organization, workspace, request, *context, include_other_sections=True,
        )
        return [item.model_dump(mode="json", exclude={"policy_metadata": {"supersedes_id"}})
                for item in results]

    async def list_selected():
        documents = await scoped_documents(scope, organization, workspace, *context)
        return [
            {"document_id": str(doc.id), "document_name": doc.original_filename}
            for doc in sorted(documents.values(), key=lambda item: (item.original_filename, item.id))
        ]

    async def get_versions(document_family_id=None):
        documents = await scoped_documents(scope, organization, workspace, *context)
        versioned = [(doc, PolicyMetadata.model_validate(doc.policy_metadata))
                     for doc in documents.values() if doc.policy_metadata is not None]
        versions = [(doc, metadata) for doc, metadata in versioned
                    if document_family_id is None or metadata.document_family_id == document_family_id]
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
                          **metadata.model_dump(mode="json", exclude={"supersedes_id"}),
                          "supersedes_id": str(metadata.supersedes_id)
                          if metadata.supersedes_id in documents else None}
                         for doc, metadata in versions[:25]],
            "overlapping_versions": overlaps[:25],
            "truncated": len(versions) > 25 or len(overlaps) > 25,
        }

    async def calculator(operation, left, right):
        await scoped_documents(scope, organization, workspace, *context)
        left = Operand.model_validate(left)
        right = Operand.model_validate(right)
        return {
            "operation": operation, "result": calculate(operation, left, right),
            "left": left.model_dump(mode="json"), "right": right.model_dump(mode="json"),
        }

    return [
        search_tool("hybrid", "Primary search. Find relevant passages using BGE and BM25 with RRF."),
        search_tool("semantic", "Find passages by meaning, including conceptual paraphrases."),
        search_tool("keyword", "Find passages with exact terminology, identifiers or names."),
        search_tool("hybrid", "Find passages effective on an explicit calendar date. Unknown validity is excluded.",
                    name="temporal_search", schema=TemporalSearchArguments),
        StructuredTool.from_function(
            coroutine=get_versions, name="get_document_versions", args_schema=VersionArguments,
            description="Inspect selected policy versions and overlapping validity. Retrieve passages from each version before comparing their policies.",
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
            description="Calculate with decimal operands. Cite a retrieved source ID, exact user excerpt, "
            "previous calculation ID or explicit mathematical constant for each operand.",
        ),
    ]


async def invoke_tool(tool: StructuredTool, arguments: dict):
    try:
        return await tool.ainvoke(arguments)
    except HTTPException as exc:
        if exc.status_code in (401, 403):
            raise
        return {"error": str(exc.detail)}
    except ValidationError:
        return {"error": "Arguments do not match the tool schema"}
    except ValueError as exc:
        return {"error": str(exc)}

