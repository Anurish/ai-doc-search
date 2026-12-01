from typing import Literal
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    is_active: bool
    created_at: datetime


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    created_at: datetime


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    is_active: bool
    created_at: datetime


class DocumentResponse(BaseModel):
    processing_note: str | None = None
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    original_filename: str
    content_type: str
    byte_size: int
    sha256: str
    status: str
    created_at: datetime


class ExtractedSectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_number: int | None
    section_name: str | None
    content_type: str
    content: str
    position: int


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    position: int
    content: str
    page_number: int | None
    section_name: str | None
    embedding_model: str | None
    embedding_dimensions: int | None


class DenseSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=10, ge=1, le=100)
    document_ids: list[UUID] = Field(default_factory=list)
    page_numbers: list[int] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    title: str
    created_at: datetime


class CitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    chunk_id: UUID
    page_number: int | None
    section_name: str | None
    document_name: str | None = None
    excerpt: str


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    role: str
    content: str
    position: int
    created_at: datetime
    document_ids: list[UUID] | None = None
    citations: list[CitationResponse] = Field(default_factory=list)
    research_mode: str | None = None
    cloud_provider: str | None = None
    cloud_requests: int | None = None
    research_notice: str | None = None
    research_steps: list[str] = Field(default_factory=list)
    execution_details: list[dict[str, str]] = Field(default_factory=list)


class ChatRequest(BaseModel):
    mode: Literal["auto", "basic", "semantic", "agent"] = "basic"
    allow_cloud: bool = False
    offer_cloud_consent: bool = False
    cloud_providers: list[Literal["gemini", "groq"]] = Field(default_factory=list, max_length=2)
    question: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)
    document_ids: list[UUID] | None = None


class ComparisonRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=2, max_length=20)


class StructuredExtractionRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=20)
    json_schema: dict = Field(alias="schema", min_length=1)


class WorkflowStartRequest(BaseModel):
    kind: str = Field(pattern=r"^(ingestion|qa|comparison|extraction|review|research)$")
    input: dict = Field(default_factory=dict)


class ResearchWorkflowInput(ChatRequest):
    conversation_id: UUID
    mode: Literal["auto", "basic", "semantic", "agent"] = "agent"


class WorkflowResumeRequest(BaseModel):
    approved: bool = True
    allow_cloud: bool = False
    cloud_providers: list[Literal["gemini", "groq"]] = Field(default_factory=list, max_length=2)
    question: str | None = Field(default=None, min_length=1, max_length=4000)
    document_ids: list[UUID] | None = Field(default=None, max_length=100)


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    kind: str
    status: str
    state: dict
    created_at: datetime


class ResearchConsentRequired(BaseModel):
    workflow: WorkflowResponse


class EvaluationRequest(BaseModel):
    expected_chunk_ids: list[UUID] = Field(default_factory=list)
    retrieved_chunk_ids: list[UUID] = Field(default_factory=list)
    answer: str = ""
    evidence: list[str] = Field(default_factory=list)


class EvaluationResponse(BaseModel):
    id: UUID
    metrics: dict


