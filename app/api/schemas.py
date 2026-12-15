from typing import Literal
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from typing import Annotated

from app.document_policy import PolicyMetadata


DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
NewPassword = Annotated[str, Field(min_length=12, max_length=128)]
CurrentPassword = Annotated[str, Field(min_length=1, max_length=128)]
EmailToken = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: DisplayName
    password: NewPassword


class LoginRequest(BaseModel):
    email: EmailStr
    password: CurrentPassword


class EmailRequest(BaseModel):
    email: EmailStr


class PasswordProof(BaseModel):
    password: CurrentPassword


class VerifyEmailRequest(BaseModel):
    token: EmailToken
    password: CurrentPassword | None = None


class ResetPasswordRequest(BaseModel):
    token: EmailToken
    password: NewPassword


class ChangePasswordRequest(PasswordProof):
    new_password: NewPassword


class ProfileUpdate(BaseModel):
    display_name: DisplayName


class DeleteAccountRequest(BaseModel):
    confirmation: Literal["DELETE"]
    password: CurrentPassword | None = None
    token: EmailToken | None = None


class AuthenticationOptions(BaseModel):
    email_verification: bool
    google: bool
    session_minutes: int


class GoogleAuthorization(BaseModel):
    authorization_url: str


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
    email_verified_at: datetime | None = None
    has_password: bool = True
    google_linked: bool = False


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
    policy_metadata: PolicyMetadata | None = None
    policy_sync_pending: bool = False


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


class ExecutionEvent(BaseModel):
    label: str
    status: str
    detail: str | None = None
    retrieved: int = 0
    discovered: int = 0
    effective_on: date | None = None
    policy_versions: list[str] = Field(default_factory=list)
    graph_paths: list[list[str]] = Field(default_factory=list)


class ExecutionTrace(BaseModel):
    correlation_id: UUID
    mode: Literal["basic", "semantic", "agent"]
    provider: str | None = None
    model: str | None = None
    status: Literal["complete", "partial", "failed", "blocked"]
    outcome: str
    provider_calls: int = 0
    reported_tokens: int | None = None
    usage_reports: int = 0
    stage_ms: dict[str, float] = Field(default_factory=dict)
    latency_ms: int
    retrieval: list[str]
    retrieved: int
    discovered: int
    corrective_attempts: int = 0
    calculations: int = 0
    recent_questions: int = 0
    episodic_questions: int = 0
    semantic_lookup: bool = False
    checkpoint: Literal["unused", "enabled", "clean_restart"]
    citations: Literal["verified", "none"]
    events: list[ExecutionEvent]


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
    execution_trace: ExecutionTrace | None = None
    replayed: bool = False
    execution_details: list[dict[str, str]] = Field(default_factory=list)


ResearchDataCategory = Literal["question", "document_evidence", "earlier_questions"]


class ChatRequest(BaseModel):
    utc_offset_minutes: int = Field(default=0, ge=-720, le=840)
    request_id: UUID | None = None
    mode: Literal["auto", "basic", "semantic", "agent"] = "auto"
    allow_cloud: bool = False
    extract_graph_relationships: bool = False
    effective_on: date | None = None
    offer_cloud_consent: bool = False
    cloud_providers: list[Literal["gemini", "groq", "openai"]] = Field(default_factory=list, max_length=3)
    question: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)
    document_ids: list[UUID] | None = Field(default=None, max_length=250)
    approval_id: UUID | None = None
    semantic_memory: bool | None = None
    cloud_data_categories: set[ResearchDataCategory] | None = Field(default=None, max_length=3)
    planned_source_ids: list[UUID] | None = Field(default=None, max_length=25)
    routing_preference: Literal["balanced", "cost", "latency"] | None = None
    automatic: bool = False
    automatic_fallback: Literal["provider_unavailable", "user_declined", "approval_expired"] | None = None


class ResearchApprovalResponse(BaseModel):
    approval_id: UUID
    expires_at: datetime
    provider: Literal["gemini", "groq", "openai"]
    document_ids: list[UUID]
    data_categories: list[ResearchDataCategory]


class AutomaticResearchPlan(BaseModel):
    sufficient: bool
    source_ids: list[UUID] = Field(default_factory=list, max_length=25)
    approval: ResearchApprovalResponse | None = None


class WorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    kind: str
    status: str
    state: dict
    created_at: datetime
