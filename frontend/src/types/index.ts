export interface User {
  id: string;
  email: string;
  created_at: string;
}

export interface KnowledgeBase {
  id: string;
  display_name: string;
  vectors_count: number;
  created_at: string;
}

export interface WidgetKey {
  id: string;
  kb_id: string;
  key_prefix: string;
  label: string | null;
  allowed_origins: string[] | null;
  created_at: string;
  revoked_at: string | null;
}

export interface WidgetKeyCreated extends WidgetKey {
  raw_key: string;
}

export interface SourceInfo {
  file: string;
  type: string;
  location: Record<string, unknown>;
  relevance_score: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'bot' | 'system';
  content: string;
  sources?: SourceInfo[];
  timestamp: string;
}

export interface UploadResult {
  kb_id: string;
  file: string;
  chunks: number;
  status: string;
}

export interface DocItem {
  filename: string;
  status: 'Indexed' | 'Processing';
  added: string;
  size: string;
  chunks?: number;
}

