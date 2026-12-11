export type Organization = {
  id: string;
  name: string;
  slug: string;
  created_at: string;
};

export type Workspace = {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
};

export type DocumentItem = {
  id: string;
  organization_id: string;
  workspace_id: string;
  processing_note?: string | null;
  original_filename: string;
  content_type: string;
  byte_size: number;
  sha256: string;
  status: string;
  created_at: string;
  policy_metadata?: PolicyMetadata | null;
  policy_sync_pending?: boolean;
};

export type PolicyMetadata = {
  document_family_id: string | null;
  version: string | null;
  valid_from: string | null;
  valid_to: string | null;
  open_ended: boolean;
  published_at: string | null;
  supersedes_id: string | null;
  status: string;
  applicable_scope: string | null;
  verified: boolean;
};

export type Citation = {
  id: string;
  document_id: string;
  document_name?: string | null;
  chunk_id: string;
  page_number: number | null;
  section_name: string | null;
  excerpt: string;
};

export type Conversation = {
  id: string;
  organization_id: string;
  workspace_id: string;
  title: string;
  created_at: string;
};

export type ExecutionTrace = {
  correlation_id: string;
  mode: "basic" | "semantic" | "agent";
  provider: string | null;
  model: string | null;
  status: string;
  outcome: string;
  provider_calls: number;
  reported_tokens: number | null;
  usage_reports: number;
  latency_ms: number;
  retrieval: string[];
  retrieved: number;
  discovered: number;
  corrective_attempts: number;
  calculations: number;
  recent_questions: number;
  episodic_questions: number;
  semantic_lookup: boolean;
  checkpoint: string;
  citations: string;
  events: {
    label: string;
    status: string;
    detail: string | null;
    effective_on?: string | null;
    policy_versions?: string[];
    graph_paths?: string[][];
  }[];
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  position: number;
  created_at: string;
  citations: Citation[];
  research_mode?: string | null;
  cloud_provider?: string | null;
  cloud_requests?: number | null;
  research_notice?: string | null;
  research_steps?: string[];
  execution_trace?: ExecutionTrace | null;
  replayed?: boolean;
  execution_details?: { label: string; status: string; detail?: string }[];
  document_ids?: string[] | null;
};
