import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  Check,
  Copy,
  FolderOpen,
  LifeBuoy,
  Link2,
  MessageSquare,
  Plus,
  Rocket,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  UserPlus,
  X,
} from 'lucide-react';
import { workspaceApi } from '../api/client';
import {
  ActivityEvent,
  FeedbackItem,
  KnowledgeBase,
  SupportTicketCategory,
  SupportTicketDetail,
  SupportTicketPriority,
  SupportTicketSummary,
  UserRole,
  WidgetKey,
  Workspace,
  WorkspaceInvite,
  WorkspaceMember,
  WorkspaceMembersResponse,
} from '../types';
import { copyToClipboard } from '../utils/clipboard';
import { EnvironmentBadge, KBStateBadge } from './StatusBadge';

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

function getApiErrorMessage(err: unknown, fallback: string): string {
  const axiosErr = err as { response?: { data?: { detail?: string } }; message?: string };
  return axiosErr.response?.data?.detail || axiosErr.message || fallback;
}

const KB_SKELETON_NAME_WIDTHS = ['w-28', 'w-36', 'w-24'];

export const KBListView: React.FC<{
  kbs: KnowledgeBase[];
  loading?: boolean;
  onSelectKb: (kb: KnowledgeBase) => void;
  onOpenCreateModal: () => void;
  onDeleteKb: (kb: KnowledgeBase) => void;
}> = ({ kbs, loading = false, onSelectKb, onOpenCreateModal, onDeleteKb }) => {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white leading-[1.15] tracking-[-0.02em]">
            Knowledge Bases
          </h1>
          <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
            Select a knowledge base to manage documents, test chat, or configure embed keys.
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenCreateModal}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] dark:hover:bg-[#edfce9] text-xs font-medium transition-colors"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Create knowledge base</span>
        </button>
      </div>

      <div
        className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto"
        aria-busy={loading || undefined}
      >
        {loading && (
          <span role="status" className="sr-only">
            Loading knowledge bases...
          </span>
        )}
        <table className="w-full min-w-[680px] text-left text-xs">
          <thead className="font-mono text-[11px] uppercase tracking-[0.03em] text-[#4a4a55] dark:text-[#b4b4c0] bg-[#eeece7]/50 dark:bg-[#222229] border-b border-[#d9d9dd] dark:border-[#2c2c35]">
            <tr>
              <th className="px-4 py-3">Knowledge Base</th>
              <th className="px-4 py-3">Environment</th>
              <th className="px-4 py-3 text-right">Documents</th>
              <th className="px-4 py-3 text-right">Chunks</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Last Updated</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody
            className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]"
            data-testid={loading ? 'kb-table-skeleton' : undefined}
          >
            {loading
              ? KB_SKELETON_NAME_WIDTHS.map((nameWidth, idx) => (
                  <tr key={`skeleton-${idx}`} aria-hidden="true" className="animate-pulse">
                    <td className="px-4 py-3.5">
                      <div className="flex items-center gap-2.5">
                        <div className="w-4 h-4 rounded-[3px] bg-[#e5e7eb] dark:bg-[#2c2c35] flex-shrink-0" />
                        <div className={`h-3.5 ${nameWidth} rounded-[4px] bg-[#e5e7eb] dark:bg-[#2c2c35]`} />
                      </div>
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-5 w-12 rounded-full bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-3.5 w-6 ml-auto rounded-[4px] bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-3.5 w-8 ml-auto rounded-[4px] bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-5 w-28 rounded-full bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="h-3.5 w-20 rounded-[4px] bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center justify-end gap-2">
                        <div className="h-6 w-16 rounded-[30px] bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                        <div className="h-5 w-5 rounded-[4px] bg-[#e5e7eb] dark:bg-[#2c2c35]" />
                      </div>
                    </td>
                  </tr>
                ))
              : kbs.map((kb) => (
              <tr
                key={kb.id}
                onClick={() => onSelectKb(kb)}
                className="cursor-pointer hover:bg-[#eeece7]/35 dark:hover:bg-white/5 transition-colors"
              >
                <td className="px-4 py-3.5">
                  <div className="flex items-center gap-2.5">
                    <FolderOpen className="w-4 h-4 text-[#003c33] dark:text-[#edfce9] flex-shrink-0" />
                    <span className="font-medium text-[#17171c] dark:text-white">{kb.display_name}</span>
                  </div>
                </td>
                <td className="px-4 py-3.5">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <EnvironmentBadge environment={kb.environment} />
                  </div>
                </td>
                <td className="px-4 py-3.5 text-right font-mono tabular-nums">
                  {kb.quota_document_count ?? kb.document_count} / {kb.max_documents ?? 3}
                </td>
                <td className="px-4 py-3.5 text-right font-mono tabular-nums">{kb.chunk_count}</td>
                <td className="px-4 py-3.5">
                  <KBStateBadge kb={kb} kbsCount={kbs.length} />
                </td>
                <td className="px-4 py-3.5 text-[#555562] dark:text-[#a8a8b3]">
                  {new Date(kb.updated_at || kb.created_at).toLocaleDateString()}
                </td>
                <td className="px-4 py-3.5 text-right whitespace-nowrap space-x-2">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectKb(kb);
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-[11px] font-medium hover:border-[#17171c]"
                  >
                    <span>Open</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteKb(kb);
                    }}
                    className="p-1.5 rounded-[4px] text-[#555562] hover:text-[#b30000]"
                    title={`Delete ${kb.display_name}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export const KBSettingsTab: React.FC<{
  kb: KnowledgeBase;
  canEditKb?: boolean;
  userRole?: string;
  onUpdateKb: (payload: { display_name?: string; pipeline_settings?: Record<string, unknown> }) => Promise<void>;
  onPromoteToLive: (targetName?: string) => Promise<void>;
  onDeleteKb: () => void;
}> = ({
  kb,
  canEditKb = true,
  userRole = 'viewer',
  onUpdateKb,
  onPromoteToLive,
  onDeleteKb,
}) => {
  const [name, setName] = useState(kb.display_name);
  const [botTitle, setBotTitle] = useState(String(kb.pipeline_settings?.bot_title ?? ''));
  const [topK, setTopK] = useState(Number(kb.pipeline_settings?.top_k ?? 5));
  const [saving, setSaving] = useState(false);
  const [promoting, setPromoting] = useState(false);
  const [promoteName, setPromoteName] = useState(kb.display_name);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setName(kb.display_name);
    setBotTitle(String(kb.pipeline_settings?.bot_title ?? ''));
    setTopK(Number(kb.pipeline_settings?.top_k ?? 5));
  }, [kb.id, kb.display_name, kb.pipeline_settings?.bot_title, kb.pipeline_settings?.top_k]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setError(null);
    if (!canEditKb) {
      setError(`You don't have permission to update knowledge base settings (your role is '${userRole}').`);
      return;
    }
    setSaving(true);
    try {
      await onUpdateKb({
        display_name: name.trim(),
        pipeline_settings: { top_k: topK, bot_title: botTitle.trim() },
      });
      setMsg('Knowledge base settings saved.');
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, 'Failed to save knowledge base settings.'));
    } finally {
      setSaving(false);
    }
  };

  const handlePromote = async () => {
    setMsg(null);
    setError(null);
    if (!canEditKb) {
      setError(`You don't have permission to promote knowledge bases (your role is '${userRole}').`);
      return;
    }
    setPromoting(true);
    try {
      await onPromoteToLive(promoteName.trim() || kb.display_name);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, 'Failed to promote knowledge base to live.'));
    } finally {
      setPromoting(false);
    }
  };

  const handleDeleteClick = () => {
    setMsg(null);
    setError(null);
    if (!canEditKb) {
      setError(`You don't have permission to delete knowledge bases (your role is '${userRole}').`);
      return;
    }
    onDeleteKb();
  };

  return (
    <div className="space-y-6 max-w-2xl">
      {!canEditKb && (
        <div className="p-3 rounded-[8px] bg-[#eeece7]/70 dark:bg-[#222229] border border-[#d9d9dd] dark:border-[#2c2c35] text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
          View-only access (<span className="font-mono">{userRole}</span>). Only owners, admins, and members can update or delete knowledge bases.
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/40 text-xs text-[#b30000] dark:text-[#ffad9b]"
        >
          {error}
        </div>
      )}
      {msg && (
        <div className="p-3 rounded-[8px] bg-[#edfce9] dark:bg-[#003c33] border border-[#003c33]/20 text-xs text-[#003c33] dark:text-[#edfce9]">
          {msg}
        </div>
      )}

      <form onSubmit={handleSave} className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-5 space-y-4">
        <h3 className="font-display text-lg font-normal text-[#17171c] dark:text-white">
          General &amp; Retrieval Settings
        </h3>
        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
            Knowledge Base Name
          </label>
          <input
            type="text"
            value={name}
            minLength={3}
            maxLength={60}
            onChange={(e) => setName(e.target.value)}
            className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
          />
        </div>
        <div>
          <label
            htmlFor="kb-bot-title"
            className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1"
          >
            Bot Title
          </label>
          <input
            id="kb-bot-title"
            type="text"
            value={botTitle}
            maxLength={60}
            placeholder={kb.display_name}
            onChange={(e) => setBotTitle(e.target.value)}
            className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
          />
          <p className="mt-1 text-[11px] text-[#6e6e7a] dark:text-[#9898a6]">
            Displayed as the heading in the chat widget and test chat. Leave blank to use the knowledge base name.
          </p>
        </div>
        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
            Retrieval Top-K Chunks
          </label>
          <input
            type="number"
            min={1}
            max={20}
            value={topK}
            onChange={(e) => setTopK(Number(e.target.value))}
            className="w-32 bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
          />
        </div>
        <button
          type="submit"
          disabled={saving}
          className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
        >
          {saving ? 'Saving...' : 'Save settings'}
        </button>
      </form>

      {kb.environment === 'test' && (
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/45 dark:bg-[#1b1b22] p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Rocket className="w-4 h-4 text-[#003c33] dark:text-[#edfce9]" />
            <h3 className="font-display text-lg font-normal text-[#17171c] dark:text-white">
              Promote to live
            </h3>
          </div>
          <p className="text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
            Creates a new <span className="font-mono">live</span> knowledge base copying your pipeline settings (retrieval Top-K), without copying test documents.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={promoteName}
              onChange={(e) => setPromoteName(e.target.value)}
              placeholder="Live knowledge base name"
              className="flex-1 min-w-[200px] bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs disabled:opacity-50"
            />
            <button
              type="button"
              onClick={handlePromote}
              disabled={promoting}
              className="px-4 py-2 rounded-[32px] bg-[#003c33] text-white text-xs font-medium hover:bg-[#17171c] disabled:opacity-45 transition-colors"
            >
              {promoting ? 'Promoting...' : 'Promote to live'}
            </button>
          </div>
        </div>
      )}

      <div className="rounded-[8px] border border-[#b30000]/30 bg-[#fff5f5] dark:bg-[#b30000]/15 p-5 flex items-center justify-between gap-4">
        <div>
          <h4 className="text-sm font-medium text-[#b30000] dark:text-[#ffad9b]">
            Delete knowledge base
          </h4>
          <p className="text-xs text-[#616161] dark:text-[#d9d9dd]">
            Permanently removes this knowledge base, all documents, chunks, and widget keys.
          </p>
        </div>
        <button
          type="button"
          onClick={handleDeleteClick}
          className="px-4 py-2 rounded-[32px] bg-[#b30000] text-white text-xs font-medium"
        >
          Delete
        </button>
      </div>
    </div>
  );
};

export const UsageView: React.FC<{ workspace: Workspace }> = ({ workspace }) => {
  const { usage } = workspace;
  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">Usage</h1>
        <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
          Workspace metering across queries, storage, and knowledge bases.
        </p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] p-4 bg-white dark:bg-[#1b1b22]">
          <div className="font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3]">Queries this month</div>
          <div className="font-display text-2xl mt-1 tabular-nums">
            {usage.queries_this_month}
          </div>
          <p className="text-[11px] text-[#555562] dark:text-[#a8a8b3] mt-1">
            Test widget keys: {usage.test_widget_queries_this_month ?? 0}
          </p>
        </div>
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] p-4 bg-white dark:bg-[#1b1b22]">
          <div className="font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3]">Storage used</div>
          <div className="font-display text-2xl mt-1 tabular-nums">
            {formatBytes(usage.storage_bytes)}{' '}
            <span className="text-xs text-[#555562]">/ {formatBytes(usage.storage_limit_bytes)}</span>
          </div>
        </div>
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] p-4 bg-white dark:bg-[#1b1b22]">
          <div className="font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3]">Knowledge bases</div>
          <div className="font-display text-2xl mt-1 tabular-nums">
            {usage.kbs_used}
          </div>
          <p className="text-[11px] text-[#555562] dark:text-[#a8a8b3] mt-1">
            {usage.live_kbs_count} live · {usage.test_kbs_count} test
          </p>
        </div>
      </div>
    </div>
  );
};

const ROLE_PERMISSIONS: Record<UserRole, string> = {
  owner: 'Full workspace, knowledge base, members, and key administration',
  admin: 'Manage knowledge bases, members, activity logs, settings, and widget keys',
  member: 'Create knowledge bases, upload documents, chat, and manage widget keys',
  viewer: 'Read-only access to knowledge bases, documents, and test chat',
};

const ASSIGNABLE_ROLES: Array<{ value: Exclude<UserRole, 'owner'>; label: string }> = [
  { value: 'admin', label: 'Admin' },
  { value: 'member', label: 'Member' },
  { value: 'viewer', label: 'Viewer' },
];

export const MembersView: React.FC<{
  workspace: Workspace;
  currentUserEmail?: string;
  membersData: WorkspaceMembersResponse | null;
  loadingMembers?: boolean;
  onAddMember: (payload: {
    email: string;
    password: string;
    role: UserRole;
  }) => Promise<WorkspaceMember>;
  onUpdateMemberRole: (memberId: string, role: UserRole) => Promise<void>;
  onRemoveMember: (memberId: string) => Promise<void>;
  onCreateInvite: (payload: { email: string; role: UserRole }) => Promise<WorkspaceInvite>;
  onRevokeInvite: (inviteId: string) => Promise<void>;
}> = ({
  workspace,
  currentUserEmail,
  membersData,
  loadingMembers = false,
  onAddMember,
  onUpdateMemberRole,
  onRemoveMember,
  onCreateInvite,
  onRevokeInvite,
}) => {
  const [mode, setMode] = useState<'direct' | 'invite'>('direct');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<Exclude<UserRole, 'owner'>>('member');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const members: WorkspaceMember[] = membersData?.members || [
    {
      id: workspace.id,
      email: workspace.owner_email,
      role: workspace.role,
      is_owner: true,
      created_at: new Date().toISOString(),
    },
  ];
  const invites: WorkspaceInvite[] = membersData?.invites || [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const trimmedEmail = email.trim();
    if (!trimmedEmail) return;

    if (mode === 'direct' && password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    setSubmitting(true);
    try {
      if (mode === 'direct') {
        const added = await onAddMember({ email: trimmedEmail, password, role });
        setEmail('');
        setPassword('');
        setNotice(`Added ${added.email} as ${added.role}. They can sign in immediately.`);
      } else {
        const inv = await onCreateInvite({ email: trimmedEmail, role });
        setEmail('');
        setNotice(`Invite link created for ${inv.email} (${inv.role}).`);
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to add workspace member.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">
          Members
        </h1>
        <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
          Add teammates directly or share a 7-day invite link and manage workspace roles.
        </p>
      </div>

      {/* Add / Invite Member Form */}
      <form
        onSubmit={handleSubmit}
        className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/45 dark:bg-[#1b1b22] p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <UserPlus className="w-4 h-4 text-[#003c33] dark:text-[#edfce9]" />
            <h2 className="font-display text-lg font-normal text-[#17171c] dark:text-white">
              Add team member
            </h2>
          </div>
          <div className="flex items-center gap-1.5">
            {(
              [
                { id: 'direct', label: 'Create account' },
                { id: 'invite', label: 'Invite link' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setMode(tab.id);
                  setError(null);
                }}
                className={`px-3 py-1 rounded-[30px] border text-xs font-medium transition-colors ${
                  mode === tab.id
                    ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                    : 'bg-white dark:bg-[#111115] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/40 text-xs text-[#b30000] dark:text-[#ffad9b]">
            {error}
          </div>
        )}
        {notice && (
          <div className="p-3 rounded-[8px] bg-[#edfce9] dark:bg-[#003c33] border border-[#003c33]/25 text-xs text-[#003c33] dark:text-[#edfce9]">
            {notice}
          </div>
        )}

        <div className={`grid grid-cols-1 gap-3 ${mode === 'direct' ? 'sm:grid-cols-3' : 'sm:grid-cols-2'}`}>
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
              Email
            </label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teammate@company.com"
              className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
            />
          </div>
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
              Role
            </label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as Exclude<UserRole, 'owner'>)}
              className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
            >
              {ASSIGNABLE_ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
          {mode === 'direct' && (
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
                Temporary Password
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Min 8 characters"
                className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
              />
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-[11px] text-[#555562] dark:text-[#a8a8b3]">
            {ROLE_PERMISSIONS[role]}
          </p>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] text-xs font-medium disabled:opacity-50 transition-colors"
          >
            {mode === 'direct' ? <UserPlus className="w-3.5 h-3.5" /> : <Link2 className="w-3.5 h-3.5" />}
            <span>
              {submitting
                ? 'Saving...'
                : mode === 'direct'
                ? 'Add member'
                : 'Generate invite link'}
            </span>
          </button>
        </div>
      </form>

      {/* Active Members Table */}
      <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-xs">
          <thead className="font-mono text-[11px] uppercase bg-[#eeece7]/50 dark:bg-[#222229] border-b border-[#d9d9dd] dark:border-[#2c2c35]">
            <tr>
              <th className="px-4 py-3">Member</th>
              <th className="px-4 py-3">Role</th>
              <th className="px-4 py-3">Permissions</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
            {loadingMembers && !membersData ? (
              <tr>
                <td colSpan={4} className="px-4 py-5 text-[#555562]">
                  Loading workspace members...
                </td>
              </tr>
            ) : (
              members.map((member) => {
                const isSelf = currentUserEmail?.toLowerCase() === member.email.toLowerCase();
                const editable = !member.is_owner && !isSelf;
                return (
                  <tr key={member.id}>
                    <td className="px-4 py-3.5 font-medium text-[#17171c] dark:text-white">
                      {member.email}
                      {isSelf && (
                        <span className="ml-2 px-1.5 py-0.5 rounded-[30px] bg-[#eeece7] dark:bg-[#222229] font-mono text-[10px] text-[#555562] dark:text-[#a8a8b3]">
                          you
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      {editable ? (
                        <select
                          aria-label={`Role for ${member.email}`}
                          value={member.role}
                          onChange={(e) => onUpdateMemberRole(member.id, e.target.value as UserRole)}
                          className="bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-2 py-1 font-mono text-[11px]"
                        >
                          {ASSIGNABLE_ROLES.map((r) => (
                            <option key={r.value} value={r.value}>
                              {r.value}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="font-mono uppercase text-[11px]">{member.role}</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 text-[#555562] dark:text-[#a8a8b3]">
                      {ROLE_PERMISSIONS[member.role] || ROLE_PERMISSIONS.member}
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      {editable && (
                        <button
                          type="button"
                          onClick={() => onRemoveMember(member.id)}
                          className="p-1.5 rounded-[4px] text-[#555562] hover:text-[#b30000]"
                          title={`Remove ${member.email}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Pending Invites */}
      {invites.length > 0 && (
        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
          <div className="px-4 py-3 border-b border-[#d9d9dd] dark:border-[#2c2c35] font-mono text-[11px] uppercase text-[#4a4a55] dark:text-[#b4b4c0]">
            Pending Invite Links ({invites.length})
          </div>
          <table className="w-full min-w-[600px] text-left text-xs">
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {invites.map((inv) => (
                <tr key={inv.id}>
                  <td className="px-4 py-3 font-medium">{inv.email}</td>
                  <td className="px-4 py-3 font-mono uppercase text-[11px]">{inv.role}</td>
                  <td className="px-4 py-3 text-[#555562] dark:text-[#a8a8b3]">
                    Expires {new Date(inv.expires_at).toLocaleDateString()}
                  </td>
                  <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={async () => {
                        await copyToClipboard(inv.invite_url);
                        setCopiedId(inv.id);
                        setTimeout(() => setCopiedId(null), 2000);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-[11px] font-medium hover:border-[#17171c]"
                    >
                      {copiedId === inv.id ? (
                        <>
                          <Check className="w-3 h-3 text-[#003c33]" />
                          <span>Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" />
                          <span>Copy link</span>
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => onRevokeInvite(inv.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[30px] border border-[#b30000]/30 text-[#b30000] text-[11px]"
                    >
                      Revoke
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export const ApiWebhooksView: React.FC<{
  workspace: Workspace;
  allKeys: WidgetKey[];
}> = ({ workspace, allKeys }) => (
  <div className="space-y-6 max-w-4xl">
    <div>
      <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">
        API &amp; Webhooks
      </h1>
      <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
        Public widget keys across your knowledge bases and configured API endpoints.
      </p>
    </div>

    <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-4 space-y-2 text-xs">
      <div className="font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3]">
        Configured Endpoints ({workspace.urls.environment})
      </div>
      <div>
        <span className="text-[#555562] dark:text-[#a8a8b3]">Public API URL: </span>
        <span className="font-mono">{workspace.urls.public_api_url}</span>
      </div>
      <div>
        <span className="text-[#555562] dark:text-[#a8a8b3]">Widget CDN URL: </span>
        <span className="font-mono">{workspace.urls.widget_cdn_url}</span>
      </div>
    </div>

    <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="font-mono text-[11px] uppercase bg-[#eeece7]/50 dark:bg-[#222229] border-b border-[#d9d9dd] dark:border-[#2c2c35]">
          <tr>
            <th className="px-4 py-3">Widget Key</th>
            <th className="px-4 py-3">Knowledge Base</th>
            <th className="px-4 py-3">Environment</th>
            <th className="px-4 py-3">Rate Limit</th>
            <th className="px-4 py-3">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
          {allKeys.length === 0 ? (
            <tr>
              <td colSpan={5} className="px-4 py-6 text-center text-[#555562]">
                No widget keys created yet. Open a knowledge base&apos;s Embed tab to generate one.
              </td>
            </tr>
          ) : (
            allKeys.map((wk) => (
              <tr key={wk.id}>
                <td className="px-4 py-3 font-mono">{wk.key_prefix}...</td>
                <td className="px-4 py-3">{wk.kb_name || wk.kb_id}</td>
                <td className="px-4 py-3">
                  <EnvironmentBadge environment={wk.environment} compact />
                </td>
                <td className="px-4 py-3 font-mono">{wk.rate_limit}/min</td>
                <td className="px-4 py-3 font-mono uppercase text-[11px]">{wk.status}</td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  </div>
);

export const ActivityView: React.FC<{
  events: ActivityEvent[];
  feedback: FeedbackItem[];
}> = ({ events, feedback }) => (
  <div className="space-y-6 max-w-4xl">
    <div>
      <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">Activity</h1>
      <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
        Recent audit events and answer feedback ratings for your workspace.
      </p>
    </div>

    <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
      <div className="px-4 py-3 border-b border-[#d9d9dd] dark:border-[#2c2c35] font-mono text-[11px] uppercase text-[#4a4a55] dark:text-[#b4b4c0]">
        Audit Log
      </div>
      <table className="w-full text-left text-xs">
        <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
          {events.length === 0 ? (
            <tr>
              <td className="px-4 py-5 text-[#555562]">No activity recorded yet.</td>
            </tr>
          ) : (
            events.slice(0, 30).map((ev) => (
              <tr key={ev.id}>
                <td className="px-4 py-2.5 font-mono text-[11px]">{ev.action}</td>
                <td className="px-4 py-2.5 text-[#555562] dark:text-[#a8a8b3]">
                  {Object.keys(ev.extra || {}).length > 0 ? JSON.stringify(ev.extra) : '—'}
                </td>
                <td className="px-4 py-2.5 text-right text-[#555562] dark:text-[#a8a8b3]">
                  {new Date(ev.created_at).toLocaleString()}
                </td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>

    <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
      <div className="px-4 py-3 border-b border-[#d9d9dd] dark:border-[#2c2c35] font-mono text-[11px] uppercase text-[#4a4a55] dark:text-[#b4b4c0]">
        Chat Feedback Ratings
      </div>
      <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
        {feedback.length === 0 ? (
          <p className="px-4 py-5 text-xs text-[#555562]">No feedback ratings recorded yet.</p>
        ) : (
          feedback.map((fb) => (
            <div key={fb.id} className="px-4 py-3 text-xs space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  {fb.rating === 'up' ? (
                    <ThumbsUp className="w-3.5 h-3.5 text-[#003c33]" />
                  ) : (
                    <ThumbsDown className="w-3.5 h-3.5 text-[#b30000]" />
                  )}
                  <span>{fb.query}</span>
                </span>
                {fb.reason_code && (
                  <span className="font-mono text-[10px] px-2 py-0.5 rounded-[30px] bg-[#fff5f5] text-[#b30000]">
                    {fb.reason_code}
                  </span>
                )}
              </div>
              {fb.comment && <p className="text-[#555562] dark:text-[#a8a8b3]">{fb.comment}</p>}
            </div>
          ))
        )}
      </div>
    </div>
  </div>
);

export const SettingsView: React.FC<{
  workspace: Workspace;
  canEditWorkspace?: boolean;
  onUpdateWorkspaceName: (name: string) => Promise<void>;
}> = ({ workspace, canEditWorkspace = true, onUpdateWorkspaceName }) => {
  const [name, setName] = useState(workspace.workspace_name);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setError(null);
    setSaved(false);
    if (!canEditWorkspace) {
      setError("You don't have permission to update workspace settings.");
      return;
    }
    setSaving(true);
    try {
      await onUpdateWorkspaceName(name.trim());
      setSaved(true);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, 'Failed to update workspace settings.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div>
        <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">Settings</h1>
        <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
          Workspace identity and environment configuration.
        </p>
      </div>
      <form
        onSubmit={handleSave}
        className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-5 space-y-4"
      >
        {error && (
          <div
            role="alert"
            className="p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/40 text-xs text-[#b30000] dark:text-[#ffad9b]"
          >
            {error}
          </div>
        )}
        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
            Workspace Name
          </label>
          <input
            type="text"
            value={name}
            minLength={2}
            maxLength={120}
            disabled={!canEditWorkspace}
            onChange={(e) => setName(e.target.value)}
            className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-sm disabled:opacity-55"
          />
        </div>
        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={saving || !canEditWorkspace}
            className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium disabled:opacity-45"
          >
            {saving ? 'Saving...' : 'Save workspace'}
          </button>
          {!canEditWorkspace && (
            <span className="text-xs text-[#555562] dark:text-[#a8a8b3]">
              Only workspace owners or admins can rename this workspace.
            </span>
          )}
          {saved && <span className="text-xs text-[#003c33] dark:text-[#edfce9]">Saved</span>}
        </div>
      </form>
    </div>
  );
};

function ticketStatusClass(status: string): string {
  const s = (status || '').toLowerCase();
  if (s === 'resolved' || s === 'closed') {
    return 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border-[#003c33]/25 dark:border-[#489688]/40';
  }
  if (s === 'waiting_on_customer' || s === 'in_progress') {
    return 'bg-[#fff7ed] dark:bg-[#ff7759]/15 text-[#9a3412] dark:text-[#ffad9b] border-[#ff7759]/60';
  }
  return 'bg-[#f1f5ff] dark:bg-[#1863dc]/20 text-[#103e8c] dark:text-[#9dc0f6] border-[#1863dc]/35';
}

function formatTicketStatus(status: string): string {
  return (status || 'open').replace(/_/g, ' ');
}

export const SupportView: React.FC<{
  workspace: Workspace;
  kbs: KnowledgeBase[];
}> = ({ workspace, kbs }) => {
  const [tickets, setTickets] = useState<SupportTicketSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SupportTicketDetail | null>(null);
  const [loadingList, setLoadingList] = useState<boolean>(true);
  const [loadingDetail, setLoadingDetail] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState<boolean>(false);
  const [subject, setSubject] = useState<string>('');
  const [category, setCategory] = useState<SupportTicketCategory>('technical');
  const [priority, setPriority] = useState<SupportTicketPriority>('normal');
  const [kbId, setKbId] = useState<string>('');
  const [traceId, setTraceId] = useState<string>('');
  const [description, setDescription] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const [replyText, setReplyText] = useState<string>('');
  const [replying, setReplying] = useState<boolean>(false);
  const [updatingStatus, setUpdatingStatus] = useState<boolean>(false);

  const loadTicketDetail = async (id: string) => {
    try {
      setLoadingDetail(true);
      const res = await workspaceApi.getTicket(id);
      setDetail(res.data);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to load ticket conversation.'));
    } finally {
      setLoadingDetail(false);
    }
  };

  const loadTickets = async (preferId?: string) => {
    try {
      setLoadingList(true);
      setError(null);
      const res = await workspaceApi.listTickets();
      const items = res.data.items || [];
      setTickets(items);
      const targetId = preferId ?? (selectedId && items.some((t) => t.id === selectedId) ? selectedId : items[0]?.id || null);
      setSelectedId(targetId);
      if (targetId) {
        await loadTicketDetail(targetId);
      } else {
        setDetail(null);
      }
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to load support tickets.'));
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    loadTickets();
  }, [workspace.id]);

  const handleSelectTicket = async (id: string) => {
    setSelectedId(id);
    await loadTicketDetail(id);
  };

  const handleCreateTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    setModalError(null);
    try {
      setSubmitting(true);
      const res = await workspaceApi.createTicket({
        subject: subject.trim(),
        message: description.trim(),
        category,
        priority,
        kb_id: kbId || undefined,
        trace_id: traceId.trim() || undefined,
      });
      setCreateOpen(false);
      setSubject('');
      setDescription('');
      setKbId('');
      setTraceId('');
      setNotice(`Ticket ${res.data.ticket_number} submitted. Platform support staff can now view and respond.`);
      await loadTickets(res.data.id);
    } catch (err) {
      setModalError(getApiErrorMessage(err, 'Failed to submit support ticket.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !replyText.trim()) return;
    try {
      setReplying(true);
      setError(null);
      const res = await workspaceApi.replyTicket(detail.id, replyText.trim());
      setDetail(res.data);
      setReplyText('');
      setTickets((prev) =>
        prev.map((t) => (t.id === res.data.id ? { ...t, status: res.data.status, message_count: res.data.message_count, updated_at: res.data.updated_at } : t)),
      );
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to send reply.'));
    } finally {
      setReplying(false);
    }
  };

  const handleToggleClose = async () => {
    if (!detail) return;
    const nextStatus = detail.status === 'closed' ? 'open' : 'closed';
    try {
      setUpdatingStatus(true);
      setError(null);
      const res = await workspaceApi.updateTicketStatus(detail.id, nextStatus);
      setDetail(res.data);
      setTickets((prev) =>
        prev.map((t) => (t.id === res.data.id ? { ...t, status: res.data.status, updated_at: res.data.updated_at } : t)),
      );
    } catch (err) {
      setError(getApiErrorMessage(err, 'Unable to update ticket status.'));
    } finally {
      setUpdatingStatus(false);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white">Support</h1>
          <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
            Raise support requests for platform owners and support staff, track triage status, and reply in-thread.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setModalError(null);
            setCreateOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#003c33] text-white text-xs font-medium hover:bg-[#002a24]"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Raise Ticket</span>
        </button>
      </div>

      {notice && (
        <div
          role="status"
          className="rounded-[12px] border border-[#003c33]/30 bg-[#edfce9] dark:bg-[#003c33]/25 p-4 text-xs text-[#003c33] dark:text-[#edfce9] flex items-center justify-between gap-3"
        >
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="text-xs underline">
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-[12px] border border-[#b30000]/40 bg-[#fff5f5] dark:bg-[#b30000]/15 p-4 text-xs text-[#b30000] dark:text-[#ffad9b]"
        >
          {error}
        </div>
      )}

      {loadingList ? (
        <div className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-6 text-xs text-[#555562] dark:text-[#a8a8b3]">
          Loading tickets...
        </div>
      ) : tickets.length === 0 ? (
        <div className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-8 text-center space-y-3">
          <div className="w-10 h-10 rounded-full bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] flex items-center justify-center mx-auto">
            <LifeBuoy className="w-5 h-5" />
          </div>
          <h2 className="font-display text-lg text-[#17171c] dark:text-white">No support tickets yet</h2>
          <p className="text-xs text-[#555562] dark:text-[#a8a8b3] max-w-md mx-auto">
            Need help with ingestion, widget embedding, or a trace ID? Raise a ticket and our support team will respond directly here.
          </p>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#003c33] text-white text-xs font-medium hover:bg-[#002a24]"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Create First Ticket</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-5 rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-hidden">
            <div className="px-4 py-3 border-b border-[#e5e7eb] dark:border-[#2c2c35] font-mono text-[11px] uppercase text-[#4a4a55] dark:text-[#b4b4c0]">
              Workspace Tickets ({tickets.length})
            </div>
            <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {tickets.map((t) => {
                const isSelected = t.id === selectedId;
                return (
                  <button
                    key={t.id}
                    type="button"
                    data-testid={`ticket-row-${t.ticket_number}`}
                    onClick={() => handleSelectTicket(t.id)}
                    className={`w-full text-left p-4 transition-colors space-y-1.5 ${
                      isSelected
                        ? 'bg-[#f4f3ef] dark:bg-[#23232c]'
                        : 'hover:bg-[#fafaf8] dark:hover:bg-[#202028]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-[#003c33] dark:text-[#edfce9]">
                        {t.ticket_number}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-[30px] border font-mono text-[10px] uppercase whitespace-nowrap ${ticketStatusClass(t.status)}`}
                      >
                        {formatTicketStatus(t.status)}
                      </span>
                    </div>
                    <div className="text-xs font-medium text-[#17171c] dark:text-white line-clamp-2">
                      {t.subject}
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-[#555562] dark:text-[#a8a8b3]">
                      <span className="capitalize">
                        {t.category} · {t.priority}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MessageSquare className="w-3 h-3" />
                        {t.message_count}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-7 rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-5 space-y-4">
            {loadingDetail && !detail ? (
              <div className="text-xs text-[#555562] dark:text-[#a8a8b3]">Loading conversation...</div>
            ) : detail ? (
              <>
                <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-[#e5e7eb] dark:border-[#2c2c35]">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs text-[#003c33] dark:text-[#edfce9]">
                        {detail.ticket_number}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-[30px] border font-mono text-[10px] uppercase ${ticketStatusClass(detail.status)}`}
                      >
                        {formatTicketStatus(detail.status)}
                      </span>
                      <span className="px-2 py-0.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] font-mono text-[10px] uppercase text-[#555562] dark:text-[#a8a8b3]">
                        {detail.priority}
                      </span>
                    </div>
                    <h2 className="font-display text-xl text-[#17171c] dark:text-white">
                      {detail.subject}
                    </h2>
                    <p className="text-[11px] text-[#555562] dark:text-[#a8a8b3]">
                      Opened by {detail.created_by_email}
                      {detail.assigned_staff_email ? ` · Assigned to ${detail.assigned_staff_email}` : ' · Awaiting staff assignment'}
                      {detail.trace_id ? ` · Trace ${detail.trace_id}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={updatingStatus}
                    onClick={handleToggleClose}
                    className="px-3.5 py-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] text-xs font-medium text-[#17171c] dark:text-white hover:border-[#17171c] disabled:opacity-50"
                  >
                    {detail.status === 'closed' ? 'Reopen Ticket' : 'Close Ticket'}
                  </button>
                </div>

                <div className="space-y-3 max-h-[380px] overflow-y-auto pr-1">
                  {detail.messages.map((msg) => {
                    const isStaff = msg.author_type === 'staff';
                    return (
                      <div
                        key={msg.id}
                        className={`rounded-[10px] border p-3.5 text-xs space-y-1.5 ${
                          isStaff
                            ? 'border-[#003c33]/30 bg-[#edfce9]/65 dark:bg-[#003c33]/30'
                            : 'border-[#e5e7eb] dark:border-[#2c2c35] bg-[#fafaf8] dark:bg-[#14141a]'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-[#17171c] dark:text-white">
                            {isStaff ? `${msg.author_name || msg.author_email} (Platform Support)` : msg.author_email}
                          </span>
                          <span className="text-[10px] text-[#555562] dark:text-[#a8a8b3]">
                            {new Date(msg.created_at).toLocaleString()}
                          </span>
                        </div>
                        <p className="text-xs text-[#212121] dark:text-[#e4e4e7] whitespace-pre-wrap leading-relaxed">
                          {msg.body}
                        </p>
                      </div>
                    );
                  })}
                </div>

                <form onSubmit={handleSendReply} className="space-y-2.5 pt-2 border-t border-[#e5e7eb] dark:border-[#2c2c35]">
                  <label htmlFor="customer-ticket-reply" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3]">
                    Reply in thread
                  </label>
                  <textarea
                    id="customer-ticket-reply"
                    rows={3}
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder="Add more context or respond to support..."
                    className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                    required
                  />
                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={replying || !replyText.trim()}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#003c33] text-white text-xs font-medium hover:bg-[#002a24] disabled:opacity-50"
                    >
                      <Send className="w-3.5 h-3.5" />
                      <span>{replying ? 'Sending...' : 'Send Reply'}</span>
                    </button>
                  </div>
                </form>
              </>
            ) : null}
          </div>
        </div>
      )}

      {createOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="raise-ticket-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-lg rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="raise-ticket-dialog-title" className="font-display text-xl text-[#17171c] dark:text-white">
                  Raise a Support Ticket
                </h3>
                <p className="text-xs text-[#555562] dark:text-[#a8a8b3] mt-1">
                  Your ticket goes directly to the platform owners and support engineers.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close ticket modal"
                onClick={() => setCreateOpen(false)}
                className="p-1 rounded-md text-[#555562] hover:text-[#17171c] dark:text-[#a8a8b3] dark:hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateTicket} className="space-y-3.5">
              <div>
                <label htmlFor="ticket-subject-input" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                  Subject
                </label>
                <input
                  id="ticket-subject-input"
                  type="text"
                  minLength={3}
                  maxLength={200}
                  required
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Short summary of the issue or request"
                  className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="ticket-category-select" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                    Category
                  </label>
                  <select
                    id="ticket-category-select"
                    value={category}
                    onChange={(e) => setCategory(e.target.value as SupportTicketCategory)}
                    className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                  >
                    <option value="technical">Technical Support</option>
                    <option value="bug">Bug Report</option>
                    <option value="security">Security</option>
                    <option value="general">General Question</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="ticket-priority-select" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                    Priority
                  </label>
                  <select
                    id="ticket-priority-select"
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as SupportTicketPriority)}
                    className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                  >
                    <option value="low">Low</option>
                    <option value="normal">Normal</option>
                    <option value="high">High</option>
                    <option value="urgent">Urgent (Production Blocked)</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="ticket-kb-select" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                    Knowledge Base (Optional)
                  </label>
                  <select
                    id="ticket-kb-select"
                    value={kbId}
                    onChange={(e) => setKbId(e.target.value)}
                    className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                  >
                    <option value="">None / General Workspace</option>
                    {kbs.map((kb) => (
                      <option key={kb.id} value={kb.id}>
                        {kb.display_name} ({kb.environment})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="ticket-trace-input" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                    Trace / Request ID (Optional)
                  </label>
                  <input
                    id="ticket-trace-input"
                    type="text"
                    maxLength={120}
                    value={traceId}
                    onChange={(e) => setTraceId(e.target.value)}
                    placeholder="tr_..."
                    className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs font-mono text-[#17171c] dark:text-white"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="ticket-description-input" className="block font-mono text-[11px] uppercase text-[#555562] dark:text-[#a8a8b3] mb-1">
                  Description
                </label>
                <textarea
                  id="ticket-description-input"
                  rows={4}
                  minLength={5}
                  maxLength={4000}
                  required
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe what happened, expected behavior, and any relevant file names or error messages..."
                  className="w-full rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-3 py-2 text-xs text-[#17171c] dark:text-white"
                />
              </div>

              {modalError && (
                <div
                  role="alert"
                  className="rounded-[8px] border border-[#b30000]/40 bg-[#fff5f5] dark:bg-[#b30000]/15 p-3 text-xs text-[#b30000] dark:text-[#ffad9b]"
                >
                  {modalError}
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="px-4 py-2 rounded-[32px] border border-[#d9d9dd] dark:border-[#2c2c35] text-xs font-medium text-[#17171c] dark:text-white"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 rounded-[32px] bg-[#003c33] text-white text-xs font-medium hover:bg-[#002a24] disabled:opacity-60"
                >
                  {submitting ? 'Submitting...' : 'Submit Ticket'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
