import React, { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Download, Plus, RotateCcw, ShieldAlert, Zap } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import { TenantSummary } from '../types';
import {
  ActionButton,
  ConfirmActionModal,
  ErrorBanner,
  LoadingSkeleton,
  ModalDialog,
  PageHeader,
  Panel,
  StatusChip,
  SuccessBanner,
  pillTabClass,
} from '../components/Primitives';
import { DocLimitTarget, SetDocLimitModal } from '../components/SetDocLimitModal';

const DETAIL_TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'config', label: 'Config' },
  { id: 'users', label: 'Users' },
  { id: 'kbs', label: 'KBs' },
  { id: 'usage', label: 'Usage' },
  { id: 'security', label: 'Security' },
  { id: 'audit', label: 'Audit' },
] as const;

type DetailTab = (typeof DETAIL_TABS)[number]['id'];

export const TenantsPage: React.FC = () => {
  const { tenantId, tab } = useParams<{ tenantId?: string; tab?: string }>();
  if (tenantId) {
    return <TenantDetailView tenantId={tenantId} activeTab={(tab as DetailTab) || 'overview'} />;
  }
  return <TenantListView />;
};

const TenantListView: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [items, setItems] = useState<TenantSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '');
  const [tierFilter, setTierFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const [newForm, setNewForm] = useState({
    name: '',
    owner_email: '',
    region: 'us-east-1',
    isolation_tier: 'pooled_rls',
    compliance_flags: '',
    reason: '',
  });
  const [creating, setCreating] = useState(false);

  const loadTenants = async (targetPage = page) => {
    setLoading(true);
    setError(null);
    try {
      const res = await adminApi.get('/admin/tenants', {
        params: {
          page: targetPage,
          page_size: 25,
          search: search || undefined,
          status: statusFilter || undefined,
          isolation_tier: tierFilter || undefined,
        },
      });
      setItems(res.data.items);
      setTotal(res.data.total);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load tenants.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTenants(page);
  }, [page, statusFilter, tierFilter]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setSearchParams(statusFilter ? { status: statusFilter } : {});
    loadTenants(1);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const res = await adminApi.post<TenantSummary>('/admin/tenants', {
        name: newForm.name,
        owner_email: newForm.owner_email,
        region: newForm.region,
        isolation_tier: newForm.isolation_tier,
        compliance_flags: newForm.compliance_flags
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        reason: newForm.reason,
      });
      setCreateOpen(false);
      navigate(`/tenants/${res.data.tenant_id}`);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not create tenant.');
    } finally {
      setCreating(false);
    }
  };

  const exportCsv = async () => {
    const res = await adminApi.get('/admin/tenants/export', {
      params: { status: statusFilter || undefined },
      responseType: 'blob',
    });
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'tenants.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Tenant Directory"
        subtitle="Multi-tenant fleet overview with server-side pagination, isolation posture, and lifecycle controls."
        actions={
          <>
            <button
              type="button"
              onClick={exportCsv}
              className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] px-3.5 py-1.5 text-xs hover:border-[#17171c]"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export CSV</span>
            </button>
            {canWrite('tenants') && (
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-4 py-1.5 text-xs font-medium"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Create Tenant</span>
              </button>
            )}
          </>
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />

      {/* Filters */}
      <form onSubmit={handleSearchSubmit} className="flex flex-wrap items-center gap-2.5">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search name, slug, ID, owner email..."
          className="w-64 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] px-3 py-1.5 text-xs focus:border-[#9b60aa] focus:outline-none"
        />
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] px-2.5 py-1.5 text-xs"
        >
          <option value="">All statuses</option>
          <option value="active">active</option>
          <option value="soft_suspended">soft_suspended</option>
          <option value="suspended">suspended</option>
          <option value="pending_deletion">pending_deletion</option>
          <option value="deleted">deleted</option>
        </select>
        <select
          value={tierFilter}
          onChange={(e) => setTierFilter(e.target.value)}
          className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] px-2.5 py-1.5 text-xs"
        >
          <option value="">All isolation tiers</option>
          <option value="pooled_rls">pooled_rls</option>
          <option value="dedicated_namespace">dedicated_namespace</option>
          <option value="dedicated_collection">dedicated_collection</option>
          <option value="dedicated_infra">dedicated_infra</option>
        </select>
        <button
          type="submit"
          className="rounded-[30px] border border-[#17171c] dark:border-white/40 px-3.5 py-1.5 text-xs font-medium"
        >
          Apply
        </button>
      </form>

      <Panel>
        {loading ? (
          <LoadingSkeleton rows={6} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] dark:border-[#2c2c35] font-mono text-[10px] uppercase tracking-[0.03em] text-[#616161] dark:text-[#93939f]">
                  <th className="py-2.5 pr-4">Tenant</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 pr-4">Region / Tier</th>
                  <th className="py-2.5 pr-4 text-right">KBs / Docs</th>
                  <th className="py-2.5 pr-4 text-right">Queries 30d</th>
                  <th className="py-2.5 text-right">Health</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {items.map((t) => (
                  <tr
                    key={t.tenant_id}
                    onClick={() => navigate(`/tenants/${t.tenant_id}`)}
                    className="hover:bg-[#eeece7]/60 dark:hover:bg-[#222229] cursor-pointer transition-colors"
                  >
                    <td className="py-3 pr-4">
                      <div className="font-medium text-[#17171c] dark:text-white">{t.name}</div>
                      <div className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
                        {t.owner_email || t.slug}
                      </div>
                    </td>
                    <td className="py-3 pr-4">
                      <StatusChip status={t.status} />
                    </td>
                    <td className="py-3 pr-4 font-mono text-[11px]">
                      {t.region} · {t.isolation_tier}
                    </td>
                    <td className="py-3 pr-4 text-right font-mono tabular-nums">
                      {t.kb_count} / {t.document_count}
                    </td>
                    <td className="py-3 pr-4 text-right font-mono tabular-nums">{t.queries_30d}</td>
                    <td className="py-3 text-right font-mono tabular-nums">{t.health_score}</td>
                  </tr>
                ))}
                {items.length === 0 && (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-[#616161]">
                      No tenants match the current filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-4 pt-3 border-t border-[#e5e7eb] dark:border-[#2c2c35] flex items-center justify-between text-xs text-[#616161]">
          <span className="font-mono tabular-nums">Total: {total} tenants</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-[30px] border border-[#d9d9dd] px-3 py-1 disabled:opacity-40"
            >
              Prev
            </button>
            <button
              type="button"
              disabled={page * 25 >= total}
              onClick={() => setPage((p) => p + 1)}
              className="rounded-[30px] border border-[#d9d9dd] px-3 py-1 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </Panel>

      <ModalDialog open={createOpen} onClose={() => setCreateOpen(false)} title="Provision Enterprise Tenant">
        <form onSubmit={handleCreate} className="space-y-3.5 text-xs">
          <div>
            <label className="block font-mono text-[10px] uppercase mb-1">Organization Name</label>
            <input
              type="text"
              required
              value={newForm.name}
              onChange={(e) => setNewForm({ ...newForm, name: e.target.value })}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase mb-1">Owner Email</label>
            <input
              type="email"
              required
              value={newForm.owner_email}
              onChange={(e) => setNewForm({ ...newForm, owner_email: e.target.value })}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase mb-1">Isolation Tier</label>
            <select
              value={newForm.isolation_tier}
              onChange={(e) => setNewForm({ ...newForm, isolation_tier: e.target.value })}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
            >
              <option value="pooled_rls">pooled_rls</option>
              <option value="dedicated_namespace">dedicated_namespace</option>
              <option value="dedicated_collection">dedicated_collection</option>
              <option value="dedicated_infra">dedicated_infra</option>
            </select>
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase mb-1">Compliance Flags (comma separated)</label>
            <input
              type="text"
              placeholder="SOC2, GDPR, HIPAA"
              value={newForm.compliance_flags}
              onChange={(e) => setNewForm({ ...newForm, compliance_flags: e.target.value })}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] uppercase mb-1">Provisioning Reason</label>
            <input
              type="text"
              required
              minLength={4}
              placeholder="Sales contract #ENT-204"
              value={newForm.reason}
              onChange={(e) => setNewForm({ ...newForm, reason: e.target.value })}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCreateOpen(false)} className="rounded-[30px] border border-[#d9d9dd] px-4 py-2">
              Cancel
            </button>
            <button type="submit" disabled={creating} className="rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-5 py-2 font-medium">
              {creating ? 'Provisioning...' : 'Provision Tenant'}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
};

/* eslint-disable @typescript-eslint/no-explicit-any */
const TenantDetailView: React.FC<{ tenantId: string; activeTab: DetailTab }> = ({
  tenantId,
  activeTab,
}) => {
  const { canWrite } = useAdminAuth();
  const navigate = useNavigate();

  const [detail, setDetail] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [modalAction, setModalAction] = useState<
    null | 'soft_suspend' | 'hard_suspend' | 'kill_switch' | 'schedule_delete' | 'permanent_delete' | 'reactivate'
  >(null);
  const [noteBody, setNoteBody] = useState('');
  const [limitTarget, setLimitTarget] = useState<DocLimitTarget | null>(null);

  const loadDetail = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await adminApi.get(`/admin/tenants/${tenantId}`);
      setDetail(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load tenant details.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDetail();
  }, [tenantId]);

  if (loading && !detail) return <LoadingSkeleton rows={8} />;

  const summary: TenantSummary | undefined = detail?.summary;

  const executeLifecycle = async (payload: { reason: string; confirmation_phrase?: string }) => {
    if (!summary || !modalAction) return;
    if (modalAction === 'soft_suspend') {
      await adminApi.post(`/admin/tenants/${tenantId}/suspend?mode=soft`, payload);
      setNotice('Tenant soft-suspended (queries blocked, ingestion kept).');
    } else if (modalAction === 'hard_suspend') {
      await adminApi.post(`/admin/tenants/${tenantId}/suspend?mode=hard`, payload);
      setNotice('Tenant hard-suspended and all sessions revoked.');
    } else if (modalAction === 'kill_switch') {
      const res = await adminApi.post(`/admin/tenants/${tenantId}/kill-switch`, payload);
      setNotice(`Emergency kill switch triggered (${res.data.revoked_widget_keys} keys revoked).`);
    } else if (modalAction === 'schedule_delete') {
      await adminApi.post(`/admin/tenants/${tenantId}/schedule-deletion`, payload);
      setNotice('Deletion scheduled with 30-day grace window.');
    } else if (modalAction === 'permanent_delete') {
      const res = await adminApi.post(`/admin/tenants/${tenantId}/permanent-delete`, payload);
      setNotice(
        res.data?.approval_id
          ? `Permanent deletion queued for peer approval (${res.data.approval_id}).`
          : `Tenant permanently deleted and crypto-shredded (${res.data?.deletion_certificate_id || 'completed'}).`
      );
    } else if (modalAction === 'reactivate') {
      await adminApi.post(`/admin/tenants/${tenantId}/reactivate`, payload);
      setNotice('Tenant reactivated.');
    }
    await loadDetail();
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteBody.trim()) return;
    await adminApi.post(`/admin/tenants/${tenantId}/notes`, { body: noteBody });
    setNoteBody('');
    await loadDetail();
  };

  const retryStep = async (stepKey: string) => {
    await adminApi.post(`/admin/tenants/${tenantId}/provisioning/${stepKey}/retry`, {
      reason: 'Operator retried provisioning step from tenant workspace',
    });
    setNotice(`Retried provisioning step ${stepKey}.`);
    await loadDetail();
  };

  return (
    <div className="space-y-5">
      {summary && (
        <PageHeader
          title={summary.name}
          subtitle={`${summary.owner_email || summary.slug} · ${summary.region} · ${summary.isolation_tier}`}
          actions={
            <>
              {canWrite('tenants') && summary.status !== 'deleted' && (
                <>
                  {summary.status !== 'active' ? (
                    <button
                      type="button"
                      onClick={() => setModalAction('reactivate')}
                      className="rounded-[32px] bg-[#003c33] text-white px-4 py-1.5 text-xs font-medium"
                    >
                      Reactivate
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setModalAction('soft_suspend')}
                      className="rounded-[30px] border border-[#ff7759] px-3.5 py-1.5 text-xs text-[#17171c] dark:text-[#ffad9b]"
                    >
                      Soft Suspend
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setModalAction('hard_suspend')}
                    className="rounded-[30px] border border-[#b30000]/50 px-3.5 py-1.5 text-xs text-[#b30000]"
                  >
                    Hard Suspend
                  </button>
                  <button
                    type="button"
                    onClick={() => setModalAction('kill_switch')}
                    className="inline-flex items-center gap-1 rounded-[32px] bg-[#b30000] text-white px-3.5 py-1.5 text-xs font-medium"
                  >
                    <Zap className="w-3.5 h-3.5" />
                    <span>Kill Switch</span>
                  </button>
                </>
              )}
            </>
          }
        />
      )}

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      {!detail && error && (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadDetail}
            className="rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-4 py-1.5 text-xs font-medium"
          >
            Retry
          </button>
          <button
            type="button"
            onClick={() => navigate('/tenants')}
            className="rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] px-3.5 py-1.5 text-xs"
          >
            Back to Tenants
          </button>
        </div>
      )}
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {/* 8-Tab Navigation */}
      {detail && (
        <div className="flex flex-wrap gap-1.5 border-b border-[#d9d9dd] dark:border-[#2c2c35] pb-3">
          {DETAIL_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => navigate(`/tenants/${tenantId}/${t.id}`)}
              className={pillTabClass(activeTab === t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>
      )}

      {detail && activeTab === 'overview' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <Panel title="9-Step Provisioning Tracker" className="lg:col-span-6">
            <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] text-xs">
              {detail.overview.provisioning_steps.map((s: any) => (
                <div key={s.step_key} className="py-2.5 flex items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-[#616161] mr-2">{s.step_order}.</span>
                    <span>{s.step_label}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusChip status={s.status} />
                    {canWrite('tenants') && s.status !== 'completed' && (
                      <ActionButton
                        variant="info"
                        icon={<RotateCcw className="w-3 h-3" aria-hidden="true" />}
                        onClick={() => retryStep(s.step_key)}
                      >
                        Retry
                      </ActionButton>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="Lifecycle & Internal Staff Notes" className="lg:col-span-6 space-y-4">
            {canWrite('tenants') && (
              <form onSubmit={handleAddNote} className="flex gap-2">
                <input
                  type="text"
                  value={noteBody}
                  onChange={(e) => setNoteBody(e.target.value)}
                  placeholder="Add internal staff note (never shown to tenant)..."
                  className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-1.5 text-xs"
                />
                <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-1.5 text-xs">
                  Add Note
                </button>
              </form>
            )}
            <div className="space-y-2 text-xs max-h-48 overflow-y-auto">
              {detail.overview.notes.map((n: any) => (
                <div key={n.id} className="rounded-[6px] border border-[#e5e7eb] dark:border-[#2c2c35] p-2.5">
                  <div className="flex justify-between font-mono text-[10px] text-[#616161]">
                    <span>{n.author_email}</span>
                    <span>{n.created_at ? n.created_at.slice(0, 16) : '—'}</span>
                  </div>
                  <p className="mt-1">{n.body}</p>
                </div>
              ))}
            </div>

            {canWrite('tenants') && summary && summary.status !== 'deleted' && (
              <div className="pt-3 border-t border-[#e5e7eb] dark:border-[#2c2c35] flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setModalAction('schedule_delete')}
                  className="rounded-[30px] border border-[#b30000]/40 px-3 py-1 text-xs text-[#b30000]"
                >
                  Schedule Deletion (30d Grace)
                </button>
                <button
                  type="button"
                  onClick={() => setModalAction('permanent_delete')}
                  className="inline-flex items-center gap-1 rounded-[30px] bg-[#b30000] text-white px-3 py-1 text-xs"
                >
                  <ShieldAlert className="w-3.5 h-3.5" />
                  <span>Permanent Delete (2-Person Approval)</span>
                </button>
              </div>
            )}
          </Panel>
        </div>
      )}

      {detail && activeTab === 'config' && (
        <Panel title="Pipeline Configuration">
          <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-4 font-mono text-xs overflow-x-auto">
            {JSON.stringify(detail.config, null, 2)}
          </pre>
        </Panel>
      )}

      {detail && activeTab === 'users' && (
        <Panel title="Tenant Members (Metadata Only)">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                <th className="py-2">Email</th>
                <th className="py-2">Role</th>
                <th className="py-2">Auth</th>
                <th className="py-2">Status</th>
                <th className="py-2">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {detail.users.map((u: any) => (
                <tr key={u.id}>
                  <td className="py-2.5">{u.email}</td>
                  <td className="py-2.5 font-mono">{u.role}</td>
                  <td className="py-2.5">{u.auth_method}</td>
                  <td className="py-2.5"><StatusChip status={u.is_active ? 'active' : 'disabled'} /></td>
                  <td className="py-2.5 font-mono">{u.created_at ? u.created_at.slice(0, 10) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}

      {detail && activeTab === 'kbs' && (
        <Panel title="Knowledge Bases & Documents (Zero Content Exposure)">
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {detail.kbs.knowledge_bases.map((kb: any) => (
                <div key={kb.id} className="rounded-[8px] border border-[#d9d9dd] dark:border-[#363640] p-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium truncate">{kb.display_name}</span>
                    <StatusChip status={kb.environment} />
                  </div>
                  <div className="font-mono text-[11px] text-[#616161]">{kb.id}</div>
                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#e5e7eb] dark:border-[#2c2c35]">
                    <span className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
                      Docs: {kb.quota_doc_count ?? 0} / {kb.max_documents ?? 3}
                    </span>
                    {canWrite('kb_ops') && (
                      <ActionButton
                        variant="neutral"
                        onClick={() =>
                          setLimitTarget({
                            kbId: kb.id,
                            name: kb.display_name,
                            tenantName: summary?.name,
                            currentLimit: kb.max_documents ?? 3,
                            usedDocs: kb.quota_doc_count ?? 0,
                          })
                        }
                      >
                        Set Limit
                      </ActionButton>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Filename</th>
                  <th className="py-2">Stage</th>
                  <th className="py-2 text-right">Chunks</th>
                  <th className="py-2 text-right">Size</th>
                  <th className="py-2">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {detail.kbs.documents.map((d: any) => (
                  <tr key={d.id}>
                    <td className="py-2">{d.filename}</td>
                    <td className="py-2"><StatusChip status={d.stage} /></td>
                    <td className="py-2 text-right font-mono">{d.chunks_count}</td>
                    <td className="py-2 text-right font-mono">{d.size_bytes} B</td>
                    <td className="py-2 font-mono text-[#b30000]">{d.error_code || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {detail && activeTab === 'usage' && (
        <Panel title="Tenant Usage & Budget">
          <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-4 font-mono text-xs overflow-x-auto">
            {JSON.stringify(detail.usage, null, 2)}
          </pre>
        </Panel>
      )}

      {detail && activeTab === 'security' && (
        <Panel title="Isolation, KMS Encryption & PII Posture">
          <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-4 font-mono text-xs overflow-x-auto">
            {JSON.stringify(detail.security, null, 2)}
          </pre>
        </Panel>
      )}

      {detail && activeTab === 'audit' && (
        <Panel title="Tenant-Scoped Audit Events">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                <th className="py-2">Seq</th>
                <th className="py-2">Action</th>
                <th className="py-2">Outcome</th>
                <th className="py-2">Reason</th>
                <th className="py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {detail.audit.map((a: any) => (
                <tr key={a.event_id}>
                  <td className="py-2 font-mono">{a.sequence_number}</td>
                  <td className="py-2 font-mono">{a.action}</td>
                  <td className="py-2"><StatusChip status={a.outcome} /></td>
                  <td className="py-2">{a.reason || '—'}</td>
                  <td className="py-2 font-mono">{a.timestamp ? a.timestamp.slice(0, 19) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}

      {summary && (
        <ConfirmActionModal
          open={modalAction !== null}
          onClose={() => setModalAction(null)}
          title={
            modalAction === 'kill_switch'
              ? 'Emergency Tenant Kill Switch'
              : modalAction === 'permanent_delete'
              ? 'Request Permanent Tenant Deletion'
              : modalAction === 'hard_suspend'
              ? 'Hard Suspend Tenant'
              : modalAction === 'schedule_delete'
              ? 'Schedule Tenant Deletion'
              : modalAction === 'reactivate'
              ? 'Reactivate Tenant'
              : 'Soft Suspend Tenant'
          }
          description={
            modalAction === 'kill_switch'
              ? 'Immediately disables all widget/API keys, user sessions, and ingestion for this tenant.'
              : modalAction === 'permanent_delete'
              ? 'Requires two-person approval. Destroys tenant KMS key (crypto-shredding) and purges all vector collections.'
              : 'Every lifecycle transition is immutably recorded in the hash-chained audit trail.'
          }
          expectedPhrase={
            modalAction === 'kill_switch'
              ? `KILL ${summary.slug}`
              : modalAction === 'permanent_delete'
              ? `DELETE ${summary.slug}`
              : modalAction === 'hard_suspend' || modalAction === 'schedule_delete'
              ? summary.slug
              : undefined
          }
          danger={modalAction !== 'reactivate'}
          onConfirm={executeLifecycle}
        />
      )}

      <SetDocLimitModal
        target={limitTarget}
        onClose={() => setLimitTarget(null)}
        onSaved={async (_kbId, newLimit) => {
          setNotice(`Document upload limit updated to ${newLimit}.`);
          await loadDetail();
        }}
      />
    </div>
  );
};
