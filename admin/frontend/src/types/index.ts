export type StaffRole = 'owner' | 'ops' | 'support' | 'finance' | 'security' | 'cs' | 'analyst';

export interface StaffProfile {
  id: string;
  email: string;
  name: string;
  role_id: StaffRole;
  status: string;
  mfa_enabled: boolean;
  mfa_methods: string[];
  assigned_tenant_ids: string[] | null;
  permissions: Record<string, string[]>;
  session_id: string;
  session_expires_at: string;
  idle_expires_at: string;
  step_up_valid_until: string | null;
}

export interface TenantSummary {
  tenant_id: string;
  owner_user_id: string;
  name: string;
  slug: string;
  legal_name: string | null;
  status: string;
  status_reason: string | null;
  region: string;
  data_residency: string;
  isolation_tier: string;
  owner_email: string | null;
  kb_count: number;
  document_count: number;
  queries_30d: number;
  health_score: number;
  cogs_30d_cents: number | null;
  csm_owner_id: string | null;
  tags: string[];
  compliance_flags: string[];
  ingestion_paused: boolean;
  kms_key_id: string | null;
  kms_key_status: string;
  byok_enabled: boolean;
  deletion_scheduled_at: string | null;
  deletion_certificate_id: string | null;
  created_at: string;
  last_active_at: string | null;
}
