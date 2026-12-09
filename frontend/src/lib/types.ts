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
  execution_details?: { label: string; status: string; detail?: string }[];
  document_ids?: string[] | null;
};
