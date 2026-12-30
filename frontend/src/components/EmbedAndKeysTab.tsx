import React, { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Edit3,
  Key,
  RotateCw,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { KnowledgeBase, WidgetKey, WidgetKeyCreated, WorkspaceUrls } from '../types';
import { copyToClipboard } from '../utils/clipboard';
import { EnvironmentBadge, isKbEmbeddable } from './StatusBadge';

interface EmbedAndKeysTabProps {
  kb: KnowledgeBase;
  canEditKb?: boolean;
  userRole?: string;
  kbsCount: number;
  widgetKeys: WidgetKey[];
  urls: WorkspaceUrls;
  onCreateKey: (payload: {
    label?: string;
    allowed_origins?: string[];
    rate_limit?: number;
    monthly_query_cap?: number | null;
    expires_at?: string | null;
  }) => Promise<WidgetKeyCreated>;
  onUpdateKey: (
    keyId: string,
    payload: {
      label?: string;
      allowed_origins?: string[] | null;
      rate_limit?: number;
      monthly_query_cap?: number | null;
      expires_at?: string | null;
    }
  ) => Promise<void>;
  onRotateKey: (keyId: string, graceHours: number) => Promise<WidgetKeyCreated>;
  onRevokeKey: (keyId: string) => Promise<void>;
  onDeleteKey: (keyId: string) => Promise<void>;
}

const CONTAINS_PLACEHOLDER_RE = /YOUR_KB_ID|generate_a_key_first|\*\*\*\*/;

export const EmbedAndKeysTab: React.FC<EmbedAndKeysTabProps> = ({
  kb,
  canEditKb = true,
  userRole = 'viewer',
  kbsCount,
  widgetKeys,
  urls,
  onCreateKey,
  onUpdateKey,
  onRotateKey,
  onRevokeKey,
  onDeleteKey,
}) => {
  const permissionMsg = `You don't have permission to manage widget keys (your role is '${userRole}').`;
  const [activeSnippetTab, setActiveSnippetTab] = useState<'widget' | 'curl' | 'js'>('widget');
  const [snippetCopied, setSnippetCopied] = useState(false);

  // Create key form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [label, setLabel] = useState('');
  const [originsText, setOriginsText] = useState('');
  const [rateLimit, setRateLimit] = useState(60);
  const [monthlyCap, setMonthlyCap] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [creating, setCreating] = useState(false);

  // One-time raw key modal state (KEY-1)
  const [revealedKey, setRevealedKey] = useState<WidgetKeyCreated | null>(null);
  const [copiedRawKey, setCopiedRawKey] = useState(false);

  // Edit key modal state (KEY-3)
  const [editingKey, setEditingKey] = useState<WidgetKey | null>(null);
  const [editLabel, setEditLabel] = useState('');
  const [editOrigins, setEditOrigins] = useState('');
  const [editRateLimit, setEditRateLimit] = useState(60);
  const [editMonthlyCap, setEditMonthlyCap] = useState('');
  const [editExpiresAt, setEditExpiresAt] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);

  const embeddable = isKbEmbeddable(kb, kbsCount);
  const activeKey = widgetKeys.find((k) => k.status === 'active' || k.status === 'rotating') || null;

  const baseApiUrl = urls.public_api_url || window.location.origin;
  const widgetCdnUrl = urls.widget_cdn_url || baseApiUrl;

  // KEY-1: Never place a masked key in the snippet; use YOUR_WIDGET_KEY placeholder or freshly generated key
  const snippetKeyToken = 'YOUR_WIDGET_KEY';

  const rawWidgetTitle = String(kb.pipeline_settings?.bot_title ?? '').trim() || kb.display_name;
  const widgetTitleAttr = rawWidgetTitle
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  const widgetSnippet = `<!-- GlobalChatbot Embed Widget -->
<script
  src="${widgetCdnUrl}/widget.js"
  data-api-key="${snippetKeyToken}"
  data-kb-id="${kb.id}"
  data-api-url="${baseApiUrl}"
  data-title="${widgetTitleAttr}"
  data-theme-color="#17171c"
  data-position="bottom-right"
></script>`;

  const curlSnippet = `curl -X POST "${baseApiUrl}/chat" \\
  -H "X-Widget-Key: ${snippetKeyToken}" \\
  -H "Content-Type: application/json" \\
  -d '{
    "query": "What is the policy?",
    "kb_id": "${kb.id}"
  }'`;

  const jsSnippet = `const res = await fetch("${baseApiUrl}/chat", {
  method: "POST",
  headers: {
    "X-Widget-Key": "${snippetKeyToken}",
    "Content-Type": "application/json"
  },
  body: JSON.stringify({
    query: "What is the policy?",
    kb_id: "${kb.id}"
  })
});
const data = await res.json();
console.log(data.answer);`;

  const currentSnippet =
    activeSnippetTab === 'widget'
      ? widgetSnippet
      : activeSnippetTab === 'curl'
      ? curlSnippet
      : jsSnippet;

  const canCopySnippet = Boolean(activeKey) && !CONTAINS_PLACEHOLDER_RE.test(currentSnippet);

  const getErrMsg = (err: unknown, fallback: string) => {
    const axiosErr = err as { response?: { data?: { detail?: string } }; message?: string };
    return axiosErr.response?.data?.detail || axiosErr.message || fallback;
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canEditKb) {
      setKeyError(permissionMsg);
      return;
    }
    setCreating(true);
    setKeyError(null);
    try {
      const origins = originsText
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const created = await onCreateKey({
        label: label.trim() || undefined,
        allowed_origins: origins.length > 0 ? origins : undefined,
        rate_limit: rateLimit || 60,
        monthly_query_cap: monthlyCap ? Number(monthlyCap) : null,
        expires_at: expiresAt ? new Date(expiresAt).toISOString() : null,
      });
      setRevealedKey(created);
      setCopiedRawKey(false);
      setLabel('');
      setOriginsText('');
      setRateLimit(60);
      setMonthlyCap('');
      setExpiresAt('');
      setShowCreateForm(false);
    } catch (err) {
      setKeyError(getErrMsg(err, 'Failed to create widget key.'));
    } finally {
      setCreating(false);
    }
  };

  const openEditModal = (wk: WidgetKey) => {
    if (!canEditKb) {
      setKeyError(permissionMsg);
      return;
    }
    setEditingKey(wk);
    setEditLabel(wk.label || '');
    setEditOrigins((wk.allowed_origins || []).join(', '));
    setEditRateLimit(wk.rate_limit || 60);
    setEditMonthlyCap(wk.monthly_query_cap ? String(wk.monthly_query_cap) : '');
    setEditExpiresAt(wk.expires_at ? wk.expires_at.slice(0, 10) : '');
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingKey) return;
    setSavingEdit(true);
    setKeyError(null);
    try {
      const origins = editOrigins
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      await onUpdateKey(editingKey.id, {
        label: editLabel.trim() || undefined,
        allowed_origins: origins.length > 0 ? origins : null,
        rate_limit: editRateLimit || 60,
        monthly_query_cap: editMonthlyCap ? Number(editMonthlyCap) : null,
        expires_at: editExpiresAt ? new Date(editExpiresAt).toISOString() : null,
      });
      setEditingKey(null);
    } catch (err) {
      setKeyError(getErrMsg(err, 'Failed to update widget key.'));
    } finally {
      setSavingEdit(false);
    }
  };

  const handleQuickGenerate = async () => {
    if (!canEditKb) {
      setKeyError(permissionMsg);
      return;
    }
    setCreating(true);
    setKeyError(null);
    try {
      const created = await onCreateKey({
        label: `${kb.display_name} (${kb.environment})`,
        rate_limit: 60,
      });
      setRevealedKey(created);
      setCopiedRawKey(false);
    } catch (err) {
      setKeyError(getErrMsg(err, 'Failed to generate widget key.'));
    } finally {
      setCreating(false);
    }
  };

  const activeOriginsCount = activeKey?.allowed_origins?.length || 0;

  return (
    <div className="space-y-8">
      {keyError && (
        <div
          role="alert"
          className="p-3 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000] text-[#b30000] dark:text-[#ffad9b] text-xs flex items-center justify-between"
        >
          <span>{keyError}</span>
          <button type="button" onClick={() => setKeyError(null)} aria-label="Dismiss key error">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {/* Hide embed snippet until KB exists and at least 1 document is indexed */}
      {!embeddable ? (
        <div className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/45 dark:bg-[#1b1b22] p-6">
          <h2 className="font-display text-xl font-normal text-[#17171c] dark:text-white mb-1.5">
            Embed snippet unavailable
          </h2>
          <p className="text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
            Index at least one document in <span className="font-medium">{kb.display_name}</span> before generating a widget key and embedding it on your site.
          </p>
        </div>
      ) : (
        <div>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2 flex-wrap">
              <ShieldCheck className="w-4 h-4 text-[#003c33] dark:text-[#edfce9] flex-shrink-0" />
              <h2 className="font-mono text-xs uppercase tracking-[0.03em] text-[#17171c] dark:text-white">
                Embed &amp; Scoped Widget Key
              </h2>
              {/* KEY-4: Scope & restriction chips */}
              <span className="px-2.5 py-0.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7] dark:bg-[#222229] font-mono text-[11px] text-[#17171c] dark:text-white">
                Knowledge base: {kb.display_name}
              </span>
              <span className="px-2.5 py-0.5 rounded-[30px] border border-[#003c33]/20 bg-[#edfce9] dark:bg-[#003c33] font-mono text-[11px] text-[#003c33] dark:text-[#edfce9]">
                query-only
              </span>
              {kb.environment === 'test' && (
                <span className="px-2.5 py-0.5 rounded-[30px] border border-[#fb923c]/60 bg-[#fff7ed] dark:bg-[#ff7759]/20 font-mono text-[11px] text-[#9a3412] dark:text-[#ffad9b]">
                  test cap: 10/mo
                </span>
              )}
              {activeKey && (
                <>
                  {activeOriginsCount > 0 ? (
                    <span className="px-2.5 py-0.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] font-mono text-[11px] text-[#17171c] dark:text-white">
                      {activeOriginsCount} allowed {activeOriginsCount === 1 ? 'origin' : 'origins'}
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-[30px] border border-[#fb923c]/60 bg-[#fff7ed] dark:bg-[#ff7759]/20 font-mono text-[11px] text-[#9a3412] dark:text-[#ffad9b]">
                      <AlertTriangle className="w-3 h-3" />
                      <span>No origin restriction</span>
                    </span>
                  )}
                  <span className="px-2.5 py-0.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] font-mono text-[11px] text-[#17171c] dark:text-white">
                    rate limit: {activeKey.rate_limit}/min
                  </span>
                </>
              )}
            </div>

            {activeKey && (
              <div className="flex items-center gap-1.5 self-start sm:self-auto">
                {(['widget', 'curl', 'js'] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActiveSnippetTab(tab)}
                    className={`px-3 py-1 rounded-[30px] border text-xs font-medium transition-colors whitespace-nowrap ${
                      activeSnippetTab === tab
                        ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                        : 'bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35]'
                    }`}
                  >
                    {tab === 'widget' ? 'HTML Widget' : tab === 'curl' ? 'cURL' : 'JavaScript'}
                  </button>
                ))}
              </div>
            )}
          </div>

          {!activeKey ? (
            <div className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/45 dark:bg-[#1b1b22] p-6 flex flex-wrap items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-[#17171c] dark:text-white mb-1">
                  Generate a scoped widget key to get your embed snippet
                </p>
                <p className="text-xs text-[#555562] dark:text-[#a8a8b3]">
                  Keys are scoped strictly to <span className="font-medium">{kb.display_name}</span> ({kb.environment}) with read-only <span className="font-mono">query:read</span> permissions.
                  {kb.environment === 'test' && ' Test widget keys are capped at 10 queries/month — promote this KB to live for production traffic.'}
                </p>
              </div>
              <button
                type="button"
                onClick={handleQuickGenerate}
                disabled={creating}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] dark:hover:bg-[#edfce9] text-xs font-medium transition-colors disabled:opacity-50"
              >
                <Key className="w-3.5 h-3.5" />
                <span>{creating ? 'Generating...' : 'Generate widget key'}</span>
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              {kb.state === 'degraded' && (
                <div className="rounded-[8px] border border-[#fb923c]/50 bg-[#fff7ed] dark:bg-[#ff7759]/15 px-3.5 py-2 text-xs text-[#9a3412] dark:text-[#ffad9b] flex items-center gap-2">
                  <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0" />
                  <span>Some documents failed to index. The widget is live using indexed documents only.</span>
                </div>
              )}
              <div className="relative rounded-[8px] bg-[#071829] border border-[#071829] dark:border-[#2c2c35] p-4 overflow-hidden">
                <button
                  type="button"
                  disabled={!canCopySnippet}
                  onClick={async () => {
                    if (!canCopySnippet) return;
                    await copyToClipboard(currentSnippet);
                    setSnippetCopied(true);
                    setTimeout(() => setSnippetCopied(false), 2000);
                  }}
                  className="absolute top-3 right-3 flex items-center gap-1.5 px-3 py-1 rounded-[30px] bg-white/10 hover:bg-white/20 disabled:opacity-40 text-white text-[11px] font-medium transition-colors z-10"
                >
                  {snippetCopied ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-[#edfce9]" />
                      <span className="text-[#edfce9]">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
                <pre className="font-mono text-xs text-[#edfce9] overflow-x-auto whitespace-pre pr-24 leading-relaxed">
                  {currentSnippet}
                </pre>
              </div>
              <p className="text-xs text-[#555562] dark:text-[#a8a8b3]">
                Replace <span className="font-mono">YOUR_WIDGET_KEY</span> with the secret key copied when you created <span className="font-mono">{activeKey.key_prefix}...</span>. Full secrets are never stored or displayed again.
                {kb.environment === 'test' && ' Test widget keys are limited to 10 queries/month; promote the KB to live before deploying to production.'}
              </p>
              {activeSnippetTab === 'widget' && (
                <p className="text-xs text-[#555562] dark:text-[#a8a8b3]">
                  Optional privacy/security attributes: <span className="font-mono">data-persist=&quot;false&quot;</span> (disables <span className="font-mono">sessionStorage</span> chat history) and <span className="font-mono">data-allow-links=&quot;false&quot;</span> (renders URLs as plain text instead of clickable links).
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {/* KEY-3: Manage Widget Keys Section */}
      <div className="pt-6 border-t border-[#d9d9dd] dark:border-[#2c2c35]">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white">
              Widget Keys
            </h3>
            <p className="text-xs text-[#555562] dark:text-[#a8a8b3]">
              Scoped to <span className="font-medium text-[#17171c] dark:text-white">{kb.display_name}</span> ({kb.environment}). Allowed origins are checked against the HTTP Origin header.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              if (!canEditKb) {
                setKeyError(permissionMsg);
                return;
              }
              setShowCreateForm((prev) => !prev);
            }}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] text-xs font-medium transition-colors"
          >
            <Key className="w-3.5 h-3.5" />
            <span>{showCreateForm ? 'Cancel' : 'Create widget key'}</span>
          </button>
        </div>

        {showCreateForm && (
          <form
            onSubmit={handleCreate}
            className="mb-5 p-4 rounded-[8px] bg-[#eeece7]/60 dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] space-y-3"
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <div>
                <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                  Key Name
                </label>
                <input
                  type="text"
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  placeholder="e.g. Marketing Site"
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                  Allowed Origins (comma-separated)
                </label>
                <input
                  type="text"
                  value={originsText}
                  onChange={(e) => setOriginsText(e.target.value)}
                  placeholder="https://www.example.com"
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                  Rate Limit (req/min)
                </label>
                <input
                  type="number"
                  min={1}
                  max={10000}
                  value={rateLimit}
                  onChange={(e) => setRateLimit(Number(e.target.value))}
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                  Monthly Cap / Expiry
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    min={1}
                    placeholder="Cap"
                    value={monthlyCap}
                    onChange={(e) => setMonthlyCap(e.target.value)}
                    className="w-1/2 bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-2 py-2 text-xs text-[#212121] dark:text-white"
                  />
                  <input
                    type="date"
                    value={expiresAt}
                    onChange={(e) => setExpiresAt(e.target.value)}
                    className="w-1/2 bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-2 py-2 text-xs text-[#212121] dark:text-white"
                  />
                </div>
              </div>
            </div>
            {!originsText.trim() && (
              <p className="text-[11px] text-[#9a3412] dark:text-[#ffad9b] flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Any website can use this key unless you specify allowed origins.</span>
              </p>
            )}
            <button
              type="submit"
              disabled={creating}
              className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
            >
              {creating ? 'Creating...' : 'Create widget key'}
            </button>
          </form>
        )}

        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-xs">
            <thead className="font-mono text-[10px] uppercase tracking-[0.03em] text-[#4a4a55] dark:text-[#b4b4c0] bg-[#eeece7]/50 dark:bg-[#222229] border-b border-[#d9d9dd] dark:border-[#2c2c35]">
              <tr>
                <th className="px-3.5 py-2.5">Name / Prefix</th>
                <th className="px-3.5 py-2.5">Env</th>
                <th className="px-3.5 py-2.5">Scopes</th>
                <th className="px-3.5 py-2.5">Allowed Origins</th>
                <th className="px-3.5 py-2.5">Rate Limit</th>
                <th className="px-3.5 py-2.5">Last Used</th>
                <th className="px-3.5 py-2.5">Expires</th>
                <th className="px-3.5 py-2.5">Status</th>
                <th className="px-3.5 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {widgetKeys.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-[#555562] dark:text-[#a8a8b3]">
                    No widget keys generated for this knowledge base yet.
                  </td>
                </tr>
              ) : (
                widgetKeys.map((wk) => (
                  <tr key={wk.id} className="hover:bg-[#eeece7]/30 dark:hover:bg-white/5">
                    <td className="px-3.5 py-3">
                      <div className="font-medium text-[#17171c] dark:text-white">{wk.label || 'Unnamed key'}</div>
                      <div className="font-mono text-[11px] text-[#555562] dark:text-[#a8a8b3]">
                        {wk.key_prefix}...
                      </div>
                    </td>
                    <td className="px-3.5 py-3">
                      <EnvironmentBadge environment={wk.environment} compact />
                    </td>
                    <td className="px-3.5 py-3 font-mono text-[11px]">{wk.scopes.join(', ')}</td>
                    <td className="px-3.5 py-3">
                      {wk.allowed_origins && wk.allowed_origins.length > 0 ? (
                        <span className="font-mono text-[11px] text-[#17171c] dark:text-white">
                          {wk.allowed_origins.join(', ')}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-[#9a3412] dark:text-[#ffad9b]">
                          <AlertTriangle className="w-3 h-3" /> Any origin
                        </span>
                      )}
                    </td>
                    <td className="px-3.5 py-3 font-mono text-[11px] tabular-nums">{wk.rate_limit}/min</td>
                    <td className="px-3.5 py-3 text-[#555562] dark:text-[#a8a8b3]">
                      {wk.last_used_at ? new Date(wk.last_used_at).toLocaleDateString() : 'Never'}
                    </td>
                    <td className="px-3.5 py-3 text-[#555562] dark:text-[#a8a8b3]">
                      {wk.expires_at ? new Date(wk.expires_at).toLocaleDateString() : 'Never'}
                    </td>
                    <td className="px-3.5 py-3">
                      <span
                        className={`px-2 py-0.5 rounded-[30px] text-[10px] font-medium border ${
                          wk.status === 'active'
                            ? 'bg-[#edfce9] text-[#003c33] border-[#003c33]/20'
                            : wk.status === 'rotating'
                            ? 'bg-[#fff7ed] text-[#9a3412] border-[#fb923c]/50'
                            : 'bg-[#fff5f5] text-[#b30000] border-[#b30000]/30'
                        }`}
                      >
                        {wk.status}
                      </span>
                    </td>
                    <td className="px-3.5 py-3 text-right whitespace-nowrap space-x-1">
                      {wk.status !== 'revoked' && (
                        <>
                          <button
                            type="button"
                            onClick={() => openEditModal(wk)}
                            className="p-1.5 rounded-[4px] text-[#555562] hover:text-[#17171c] dark:hover:text-white"
                            title="Edit key settings"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!canEditKb) {
                                setKeyError(permissionMsg);
                                return;
                              }
                              setKeyError(null);
                              try {
                                const rotated = await onRotateKey(wk.id, 24);
                                setRevealedKey(rotated);
                                setCopiedRawKey(false);
                              } catch (err) {
                                setKeyError(getErrMsg(err, 'Failed to rotate widget key.'));
                              }
                            }}
                            className="p-1.5 rounded-[4px] text-[#1863dc] hover:bg-[#f1f5ff] dark:hover:bg-white/10"
                            title="Rotate key (24h grace period)"
                          >
                            <RotateCw className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!canEditKb) {
                                setKeyError(permissionMsg);
                                return;
                              }
                              setKeyError(null);
                              try {
                                await onRevokeKey(wk.id);
                              } catch (err) {
                                setKeyError(getErrMsg(err, 'Failed to revoke widget key.'));
                              }
                            }}
                            className="px-2 py-1 rounded-[30px] border border-[#b30000]/30 text-[#b30000] dark:text-[#ffad9b] text-[11px]"
                          >
                            Revoke
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={async () => {
                          if (!canEditKb) {
                            setKeyError(permissionMsg);
                            return;
                          }
                          setKeyError(null);
                          try {
                            await onDeleteKey(wk.id);
                          } catch (err) {
                            setKeyError(getErrMsg(err, 'Failed to delete widget key.'));
                          }
                        }}
                        className="p-1.5 rounded-[4px] text-[#555562] hover:text-[#b30000]"
                        title="Delete key"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* KEY-1: One-Time Key Reveal Modal */}
      {revealedKey && (
        <div className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[1px] flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 shadow-[0_24px_48px_rgba(0,0,0,0.22)] space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-[#003c33] dark:text-[#edfce9]" />
                <span>Copy your widget key</span>
              </h3>
              <button
                type="button"
                onClick={() => setRevealedKey(null)}
                className="p-1 rounded-full text-[#555562] hover:bg-[#eeece7]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-[#4a4a55] dark:text-[#c7c7d1]">
              Store this key securely now. For your security, the full widget key will not be shown again.
            </p>
            <div className="flex items-center justify-between gap-2 bg-[#071829] px-3.5 py-3 rounded-[8px] font-mono text-xs text-[#edfce9]">
              <span className="truncate">{revealedKey.raw_key}</span>
              <button
                type="button"
                onClick={async () => {
                  await copyToClipboard(revealedKey.raw_key);
                  setCopiedRawKey(true);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-[30px] bg-white/15 hover:bg-white/25 text-white flex-shrink-0"
              >
                {copiedRawKey ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedRawKey ? 'Copied' : 'Copy key'}</span>
              </button>
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setRevealedKey(null)}
                className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
              >
                I&apos;ve saved this key
              </button>
            </div>
          </div>
        </div>
      )}

      {/* KEY-3: Edit Key Modal */}
      {editingKey && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 shadow-[0_24px_48px_rgba(0,0,0,0.2)]">
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white">
                Edit Widget Key
              </h3>
              <button type="button" onClick={() => setEditingKey(null)} className="p-1 rounded-full">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div>
                <label className="block text-[11px] font-medium mb-1">Key Name</label>
                <input
                  type="text"
                  value={editLabel}
                  onChange={(e) => setEditLabel(e.target.value)}
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium mb-1">Allowed Origins (comma-separated)</label>
                <input
                  type="text"
                  value={editOrigins}
                  onChange={(e) => setEditOrigins(e.target.value)}
                  placeholder="https://www.example.com"
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-medium mb-1">Rate Limit (/min)</label>
                  <input
                    type="number"
                    min={1}
                    value={editRateLimit}
                    onChange={(e) => setEditRateLimit(Number(e.target.value))}
                    className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium mb-1">Monthly Cap</label>
                  <input
                    type="number"
                    min={1}
                    value={editMonthlyCap}
                    onChange={(e) => setEditMonthlyCap(e.target.value)}
                    placeholder="Unlimited"
                    className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-medium mb-1">Expiry Date</label>
                <input
                  type="date"
                  value={editExpiresAt}
                  onChange={(e) => setEditExpiresAt(e.target.value)}
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[4px] px-3 py-2 text-xs"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingKey(null)}
                  className="px-4 py-2 rounded-[30px] border border-[#d9d9dd] text-xs"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingEdit}
                  className="px-4 py-2 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
                >
                  {savingEdit ? 'Saving...' : 'Save changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
