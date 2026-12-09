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
    research_result: Literal["complete", "partial", "failed", "provider_blocked"] | None = None
    research_steps: list[str] = Field(default_factory=list)
    execution_details: list[dict[str, str]] = Field(default_factory=list)


ResearchDataCategory = Literal["question", "document_evidence", "earlier_questions"]


class ChatRequest(BaseModel):
    request_id: UUID | None = None
    mode: Literal["auto", "basic", "semantic", "agent"] = "basic"
    allow_cloud: bool = False
    offer_cloud_consent: bool = False
    cloud_providers: list[Literal["gemini", "groq"]] = Field(default_factory=list, max_length=2)
    question: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)
    document_ids: list[UUID] | None = Field(default=None, max_length=250)
    approval_id: UUID | None = None
    cloud_data_categories: set[ResearchDataCategory] | None = Field(default=None, max_length=3)


class ResearchApprovalResponse(BaseModel):
    approval_id: UUID
    expires_at: datetime
    provider: Literal["gemini", "groq"]
    document_ids: list[UUID]
    data_categories: list[ResearchDataCategory]


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    kind: str
    status: str
    state: dict
    created_at: datetime
