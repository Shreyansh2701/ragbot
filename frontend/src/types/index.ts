export type KBEnvironment = 'test' | 'live';
export type UserRole = 'owner' | 'admin' | 'member' | 'viewer';
export type KBState = 'no_kb' | 'empty' | 'indexing' | 'ready' | 'degraded' | 'failed';
export type DocumentStage =
  | 'queued'
  | 'uploading'
  | 'parsing'
  | 'chunking'
  | 'embedding'
  | 'indexed'
  | 'failed'
  | 'quarantined'
  | 'deleting'
  | 'purged';

export interface User {
  id: string;
  email: string;
  workspace_name?: string | null;
  role?: UserRole;
  created_at: string;
}

export interface OnboardingProgress {
  kb_created: boolean;
  doc_uploaded: boolean;
  chat_tested: boolean;
  widget_embedded: boolean;
}

export interface WorkspaceUsage {
  kbs_used: number;
  test_kbs_count: number;
  live_kbs_count: number;
  documents_count: number;
  chunks_count: number;
  storage_bytes: number;
  storage_limit_bytes: number;
  queries_this_month: number;
  test_widget_queries_this_month?: number;
}

export interface WorkspaceUrls {
  environment: string;
  public_api_url: string;
  widget_cdn_url: string;
  https_enforced: boolean;
}

export type SupportTicketCategory = 'general' | 'technical' | 'bug' | 'security';
export type SupportTicketPriority = 'low' | 'normal' | 'high' | 'urgent';
export type SupportTicketStatus =
  | 'open'
  | 'in_progress'
  | 'waiting_on_customer'
  | 'resolved'
  | 'closed';

export interface SupportTicketMessage {
  id: string;
  author_type: 'customer' | 'staff' | string;
  author_email: string;
  author_name?: string | null;
  body: string;
  created_at: string;
}

export interface SupportTicketSummary {
  id: string;
  ticket_number: string;
  subject: string;
  category: SupportTicketCategory | string;
  priority: SupportTicketPriority | string;
  status: SupportTicketStatus | string;
  created_by_email: string;
  kb_id?: string | null;
  trace_id?: string | null;
  assigned_staff_email?: string | null;
  message_count: number;
  last_reply_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupportTicketDetail extends SupportTicketSummary {
  messages: SupportTicketMessage[];
}

export interface SupportTicketsListResponse {
  items: SupportTicketSummary[];
}

export interface CreateSupportTicketPayload {
  subject: string;
  message: string;
  category: SupportTicketCategory;
  priority: SupportTicketPriority;
  kb_id?: string;
  trace_id?: string;
}

export interface Workspace {
  id: string;
  workspace_name: string;
  owner_email: string;
  role: UserRole;
  onboarding_progress: OnboardingProgress;
  usage: WorkspaceUsage;
  urls: WorkspaceUrls;
}

export interface KnowledgeBase {
  id: string;
  display_name: string;
  environment: KBEnvironment;
  state: KBState;
  vectors_count: number;
  chunk_count: number;
  document_count: number;
  quota_document_count?: number;
  max_documents?: number;
  indexed_document_count: number;
  failed_document_count: number;
  indexing_document_count: number;
  pipeline_settings?: Record<string, unknown>;
  created_at: string;
  updated_at?: string | null;
}

export interface WidgetKey {
  id: string;
  kb_id: string;
  kb_name?: string | null;
  environment: KBEnvironment;
  key_prefix: string;
  label: string | null;
  scopes: string[];
  allowed_origins: string[] | null;
  rate_limit: number;
  monthly_query_cap: number | null;
  monthly_queries_used: number;
  expires_at: string | null;
  last_used_at: string | null;
  grace_expires_at: string | null;
  created_at: string;
  revoked_at: string | null;
  status: 'active' | 'rotating' | 'revoked' | 'expired';
}

export interface WidgetKeyCreated {
  id: string;
  kb_id: string;
  environment: KBEnvironment;
  key_prefix: string;
  raw_key: string;
  label: string | null;
  scopes: string[];
  allowed_origins: string[] | null;
  rate_limit: number;
  monthly_query_cap: number | null;
  expires_at: string | null;
  created_at: string;
}

export interface SourceInfo {
  chunk_id?: string;
  file: string;
  type: string;
  location: Record<string, unknown>;
  relevance_score: number;
  excerpt?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'bot' | 'system';
  content: string;
  sources?: SourceInfo[];
  trace_id?: string;
  grounded?: boolean;
  feedback?: {
    rating: 'up' | 'down';
    reason_code?: string;
  };
  timestamp: string;
}

export interface UploadResult {
  document_id: string;
  kb_id: string;
  file: string;
  chunks: number;
  status: string;
  stage: string;
  is_sample?: boolean;
}

export interface DocItem {
  id: string;
  kb_id: string;
  filename: string;
  status: string;
  stage: DocumentStage;
  progress: number;
  chunks: number;
  size: string;
  size_bytes: number;
  is_sample: boolean;
  uploaded_by?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  request_id?: string | null;
  added: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface DocumentContentResponse {
  kb_id: string;
  filename: string;
  document_id: string | null;
  raw_text: string;
  chunks: Array<{
    chunk_index: number;
    text: string;
    page?: number | null;
    rows?: string | null;
  }>;
}

export interface ActivityEvent {
  id: string;
  action: string;
  kb_id: string | null;
  widget_key_id: string | null;
  ip_addr: string | null;
  extra: Record<string, unknown>;
  created_at: string;
}

export interface FeedbackItem {
  id: string;
  trace_id: string;
  kb_id: string;
  rating: 'up' | 'down';
  reason_code: string | null;
  comment: string | null;
  query: string;
  answer: string;
  config_version: string | null;
  created_at: string;
}

export interface WorkspaceMember {
  id: string;
  email: string;
  role: UserRole;
  is_owner: boolean;
  created_at: string;
}

export interface WorkspaceInvite {
  id: string;
  email: string;
  role: UserRole;
  invite_url: string;
  expires_at: string;
  created_at: string;
}

export interface WorkspaceMembersResponse {
  members: WorkspaceMember[];
  invites: WorkspaceInvite[];
}

export interface InvitePreview {
  email: string;
  role: UserRole;
  workspace_name: string;
  expires_at: string;
}
