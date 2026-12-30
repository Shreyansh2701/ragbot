import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ExternalLink, MessageSquare, RefreshCw, Search, Send } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ActionButton,
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatusChip,
  SuccessBanner,
  pillTabClass,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
interface TicketSummary {
  id: string;
  ticket_number: string;
  workspace_owner_id: string;
  tenant_id: string;
  tenant_name: string;
  created_by_email: string;
  subject: string;
  category: string;
  priority: string;
  status: string;
  kb_id?: string | null;
  trace_id?: string | null;
  assigned_staff_id?: string | null;
  assigned_staff_email?: string | null;
  message_count: number;
  last_reply_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

interface TicketMessage {
  id: string;
  author_type: string;
  author_email: string;
  author_name?: string | null;
  body: string;
  is_internal: boolean;
  created_at: string;
}

interface TicketDetail extends TicketSummary {
  messages: TicketMessage[];
}

export const SupportPage: React.FC = () => {
  const navigate = useNavigate();
  const { canWrite } = useAdminAuth();
  const canTriage = canWrite('support_tools');

  const [activeTab, setActiveTab] = useState<'tickets' | 'lookup' | 'stuck'>('tickets');

  // Tickets inbox state
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({ total: 0, open: 0, in_progress: 0, waiting_on_customer: 0 });
  const [assignableStaff, setAssignableStaff] = useState<Array<{ id: string; name: string; email: string; role_id: string }>>([]);
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [ticketQuery, setTicketQuery] = useState<string>('');
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [ticketDetail, setTicketDetail] = useState<TicketDetail | null>(null);
  const [replyBody, setReplyBody] = useState<string>('');
  const [isInternalNote, setIsInternalNote] = useState<boolean>(false);
  const [replying, setReplying] = useState<boolean>(false);
  const [updatingMeta, setUpdatingMeta] = useState<boolean>(false);

  // Search & trace lookup + stuck jobs state
  const [query, setQuery] = useState('');
  const [searchData, setSearchData] = useState<any>(null);
  const [traceId, setTraceId] = useState('');
  const [traceResult, setTraceResult] = useState<any>(null);
  const [stuck, setStuck] = useState<any>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadTicketDetail = async (id: string) => {
    try {
      const res = await adminApi.get(`/admin/support/tickets/${id}`);
      setTicketDetail(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load ticket conversation.');
    }
  };

  const loadTickets = async (preferId?: string, skipDetailFetch = false) => {
    try {
      const res = await adminApi.get('/admin/support/tickets', {
        params: {
          status: statusFilter !== 'all' ? statusFilter : undefined,
          q: ticketQuery.trim() || undefined,
        },
      });
      const items: TicketSummary[] = res.data.items || [];
      setTickets(items);
      setCounts(res.data.counts || { total: items.length, open: 0 });
      setAssignableStaff(res.data.assignable_staff || []);

      const nextId = preferId ?? (selectedTicketId && items.some((t) => t.id === selectedTicketId) ? selectedTicketId : items[0]?.id || null);
      setSelectedTicketId(nextId);
      if (nextId && !skipDetailFetch) {
        await loadTicketDetail(nextId);
      } else if (!nextId) {
        setTicketDetail(null);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load support tickets.');
    }
  };

  const loadQueue = async () => {
    setLoading(true);
    setError(null);
    try {
      await Promise.all([
        loadTickets(),
        adminApi.get('/admin/support/stuck-jobs').then((res) => setStuck(res.data)),
      ]);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load support workspace.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadQueue();
  }, []);

  useEffect(() => {
    if (!loading) {
      loadTickets();
    }
  }, [statusFilter]);

  const handleSelectTicket = async (id: string) => {
    setSelectedTicketId(id);
    await loadTicketDetail(id);
  };

  const handleReplySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticketDetail || !replyBody.trim()) return;
    setReplying(true);
    setError(null);
    setNotice(null);
    try {
      const res = await adminApi.post(`/admin/support/tickets/${ticketDetail.id}/reply`, {
        message: replyBody.trim(),
        is_internal: isInternalNote,
      });
      setTicketDetail(res.data);
      setReplyBody('');
      setNotice(isInternalNote ? 'Internal note added (hidden from customer).' : `Reply sent on ${res.data.ticket_number}.`);
      await loadTickets(res.data.id, true);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to post ticket reply.');
    } finally {
      setReplying(false);
    }
  };

  const handleUpdateTicketMeta = async (patch: { status?: string; priority?: string; assigned_staff_id?: string }) => {
    if (!ticketDetail) return;
    setUpdatingMeta(true);
    setError(null);
    setNotice(null);
    try {
      const res = await adminApi.patch(`/admin/support/tickets/${ticketDetail.id}`, patch);
      setTicketDetail(res.data);
      setNotice(`Updated ${res.data.ticket_number}.`);
      await loadTickets(res.data.id, true);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to update ticket.');
    } finally {
      setUpdatingMeta(false);
    }
  };

  const runSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (query.trim().length < 2) return;
    setError(null);
    try {
      const res = await adminApi.get('/admin/support/search', { params: { q: query.trim() } });
      setSearchData(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Search failed.');
    }
  };

  const lookupTrace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!traceId.trim()) return;
    setError(null);
    try {
      const res = await adminApi.get(`/admin/support/traces/${encodeURIComponent(traceId.trim())}`);
      setTraceResult(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Trace not found.');
    }
  };

  if (loading && !stuck && tickets.length === 0) return <LoadingSkeleton rows={5} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Support Tools"
        subtitle="Customer support tickets, global lookup across tenants/keys, and metadata-only trace inspection."
        actions={
          <ActionButton variant="neutral" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={loadQueue}>
            Refresh
          </ActionButton>
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className={pillTabClass(activeTab === 'tickets')}
          onClick={() => setActiveTab('tickets')}
        >
          Customer Tickets ({counts.open ?? 0} open / {counts.total ?? tickets.length})
        </button>
        <button
          type="button"
          className={pillTabClass(activeTab === 'lookup')}
          onClick={() => setActiveTab('lookup')}
        >
          Search &amp; Trace Lookup
        </button>
        <button
          type="button"
          className={pillTabClass(activeTab === 'stuck')}
          onClick={() => setActiveTab('stuck')}
        >
          Stuck Jobs &amp; Notes ({stuck?.stuck_documents?.length ?? 0})
        </button>
      </div>

      {activeTab === 'tickets' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5">
              {(['all', 'open', 'in_progress', 'waiting_on_customer', 'resolved', 'closed'] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={pillTabClass(statusFilter === st)}
                >
                  {st === 'all' ? 'All' : st.replace(/_/g, ' ')}
                </button>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                loadTickets();
              }}
              className="flex gap-2 text-xs"
            >
              <input
                type="text"
                value={ticketQuery}
                onChange={(e) => setTicketQuery(e.target.value)}
                placeholder="Filter by TKT #, subject, or email..."
                className="w-60 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-1.5"
              />
              <ActionButton type="submit" variant="neutral" icon={<Search className="w-3.5 h-3.5" />}>
                Filter
              </ActionButton>
            </form>
          </div>

          {tickets.length === 0 ? (
            <Panel title="Customer Ticket Queue">
              <p className="text-xs text-[#616161] dark:text-[#93939f]">
                No customer support tickets match the selected filter.
              </p>
            </Panel>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              <Panel title={`Ticket Queue (${tickets.length})`} className="lg:col-span-5">
                <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] -mx-5 -my-5">
                  {tickets.map((tk) => {
                    const selected = tk.id === selectedTicketId;
                    return (
                      <button
                        key={tk.id}
                        type="button"
                        data-testid={`admin-ticket-${tk.ticket_number}`}
                        onClick={() => handleSelectTicket(tk.id)}
                        className={`w-full text-left px-5 py-3.5 space-y-1.5 transition-colors ${
                          selected
                            ? 'bg-[#eeece7]/70 dark:bg-[#222229]'
                            : 'hover:bg-[#eeece7]/40 dark:hover:bg-[#222229]/60'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-medium text-[#003c33] dark:text-[#edfce9]">
                            {tk.ticket_number}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <StatusChip status={tk.priority} />
                            <StatusChip status={tk.status} />
                          </div>
                        </div>
                        <div className="text-xs font-medium text-[#17171c] dark:text-white line-clamp-1">
                          {tk.subject}
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[11px] text-[#616161] dark:text-[#93939f]">
                          <span className="truncate">
                            {tk.tenant_name} · {tk.created_by_email}
                          </span>
                          <span className="inline-flex items-center gap-1 whitespace-nowrap">
                            <MessageSquare className="w-3 h-3" />
                            {tk.message_count}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </Panel>

              <Panel
                title={ticketDetail ? `${ticketDetail.ticket_number} — ${ticketDetail.subject}` : 'Select a Ticket'}
                actions={
                  ticketDetail && (
                    <div className="flex flex-wrap items-center gap-2">
                      {ticketDetail.trace_id && (
                        <ActionButton
                          variant="neutral"
                          onClick={() => {
                            setTraceId(ticketDetail.trace_id || '');
                            setActiveTab('lookup');
                          }}
                        >
                          Trace {ticketDetail.trace_id}
                        </ActionButton>
                      )}
                      <ActionButton
                        variant="info"
                        icon={<ExternalLink className="w-3 h-3" />}
                        onClick={() => navigate(`/tenants/${ticketDetail.tenant_id}`)}
                      >
                        Open Tenant
                      </ActionButton>
                    </div>
                  )
                }
                className="lg:col-span-7"
              >
                {!ticketDetail ? (
                  <p className="text-xs text-[#616161]">Select a ticket from the queue to inspect and respond.</p>
                ) : (
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-3 text-xs pb-3 border-b border-[#e5e7eb] dark:border-[#2c2c35]">
                      <div className="text-[#616161] dark:text-[#93939f]">
                        Tenant: <span className="text-[#17171c] dark:text-white font-medium">{ticketDetail.tenant_name}</span> · Requester:{' '}
                        <span className="font-mono">{ticketDetail.created_by_email}</span> · Category:{' '}
                        <span className="uppercase font-mono">{ticketDetail.category}</span>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      <div>
                        <label htmlFor="admin-ticket-status" className="block font-mono text-[10px] uppercase text-[#616161] mb-1">
                          Status
                        </label>
                        <select
                          id="admin-ticket-status"
                          disabled={!canTriage || updatingMeta}
                          value={ticketDetail.status}
                          onChange={(e) => handleUpdateTicketMeta({ status: e.target.value })}
                          className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-1.5 disabled:opacity-60"
                        >
                          <option value="open">open</option>
                          <option value="in_progress">in_progress</option>
                          <option value="waiting_on_customer">waiting_on_customer</option>
                          <option value="resolved">resolved</option>
                          <option value="closed">closed</option>
                        </select>
                      </div>

                      <div>
                        <label htmlFor="admin-ticket-priority" className="block font-mono text-[10px] uppercase text-[#616161] mb-1">
                          Priority
                        </label>
                        <select
                          id="admin-ticket-priority"
                          disabled={!canTriage || updatingMeta}
                          value={ticketDetail.priority}
                          onChange={(e) => handleUpdateTicketMeta({ priority: e.target.value })}
                          className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-1.5 disabled:opacity-60"
                        >
                          <option value="low">low</option>
                          <option value="normal">normal</option>
                          <option value="high">high</option>
                          <option value="urgent">urgent</option>
                        </select>
                      </div>

                      <div>
                        <label htmlFor="admin-ticket-assignee" className="block font-mono text-[10px] uppercase text-[#616161] mb-1">
                          Assigned Staff
                        </label>
                        <select
                          id="admin-ticket-assignee"
                          disabled={!canTriage || updatingMeta}
                          value={ticketDetail.assigned_staff_id || ''}
                          onChange={(e) => handleUpdateTicketMeta({ assigned_staff_id: e.target.value })}
                          className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-1.5 disabled:opacity-60"
                        >
                          <option value="">Unassigned</option>
                          {assignableStaff.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.name} ({s.role_id})
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="space-y-2.5 max-h-[360px] overflow-y-auto pr-1">
                      {ticketDetail.messages.map((m) => (
                        <div
                          key={m.id}
                          className={`rounded-[8px] border p-3 text-xs space-y-1 ${
                            m.is_internal
                              ? 'border-[#ff7759]/60 bg-[#ffad9b]/15 dark:bg-[#ff7759]/10'
                              : m.author_type === 'staff'
                              ? 'border-[#003c33]/35 bg-[#edfce9]/65 dark:bg-[#003c33]/30'
                              : 'border-[#e5e7eb] dark:border-[#2c2c35] bg-[#fafaf8] dark:bg-[#14141a]'
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-[#17171c] dark:text-white">
                                {m.author_name || m.author_email}
                              </span>
                              <span className="font-mono text-[10px] uppercase text-[#616161]">
                                {m.is_internal
                                  ? 'Internal Note (Hidden from Customer)'
                                  : m.author_type === 'staff'
                                  ? 'Staff Reply'
                                  : 'Customer'}
                              </span>
                            </div>
                            <span className="text-[10px] text-[#616161]">
                              {new Date(m.created_at).toLocaleString()}
                            </span>
                          </div>
                          <p className="whitespace-pre-wrap text-[#212121] dark:text-[#e4e4e7] leading-relaxed">
                            {m.body}
                          </p>
                        </div>
                      ))}
                    </div>

                    {canTriage ? (
                      <form onSubmit={handleReplySubmit} className="space-y-3 pt-2 border-t border-[#e5e7eb] dark:border-[#2c2c35]">
                        <textarea
                          rows={3}
                          value={replyBody}
                          onChange={(e) => setReplyBody(e.target.value)}
                          placeholder={isInternalNote ? 'Write an internal note for staff only...' : 'Write a reply visible to the customer workspace...'}
                          className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-xs"
                          required
                        />
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <label className="inline-flex items-center gap-2 text-xs text-[#616161] dark:text-[#d9d9dd] cursor-pointer">
                            <input
                              type="checkbox"
                              checked={isInternalNote}
                              onChange={(e) => setIsInternalNote(e.target.checked)}
                              className="rounded border-[#d9d9dd]"
                            />
                            <span>Internal staff note (hidden from customer)</span>
                          </label>
                          <ActionButton
                            type="submit"
                            variant={isInternalNote ? 'neutral' : 'positive'}
                            loading={replying}
                            icon={<Send className="w-3 h-3" />}
                          >
                            {isInternalNote ? 'Post Internal Note' : 'Send Reply'}
                          </ActionButton>
                        </div>
                      </form>
                    ) : (
                      <p className="text-xs text-[#616161]">Read-only support access: your role cannot reply or triage tickets.</p>
                    )}
                  </div>
                )}
              </Panel>
            </div>
          )}
        </div>
      )}

      {activeTab === 'lookup' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Panel title="Global Cross-Entity Search">
            <form onSubmit={runSearch} className="flex gap-2 text-xs">
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Tenant name/ID, email, TKT #, KB ID, wk_ prefix..."
                className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
              />
              <button type="submit" className="inline-flex items-center gap-1 rounded-[32px] bg-[#17171c] text-white px-4 py-2">
                <Search className="w-3.5 h-3.5" />
                <span>Search</span>
              </button>
            </form>
            {searchData && (
              <div className="mt-4 space-y-2 text-xs">
                {(searchData.tickets || []).map((tk: any) => (
                  <button
                    key={tk.id}
                    type="button"
                    onClick={() => {
                      setSelectedTicketId(tk.id);
                      loadTicketDetail(tk.id);
                      setActiveTab('tickets');
                    }}
                    className="w-full flex justify-between border-b border-[#e5e7eb] py-2 hover:text-[#1863dc]"
                  >
                    <span>
                      <span className="font-mono">{tk.ticket_number}</span> · {tk.subject}
                    </span>
                    <StatusChip status={tk.status} />
                  </button>
                ))}
                {searchData.tenants.map((t: any) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => navigate(`/tenants/${t.id}`)}
                    className="w-full flex justify-between border-b border-[#e5e7eb] py-2 hover:text-[#1863dc]"
                  >
                    <span>Tenant: {t.name}</span>
                    <StatusChip status={t.status} />
                  </button>
                ))}
                {searchData.users.map((u: any) => (
                  <div key={u.id} className="flex justify-between border-b border-[#e5e7eb] py-2">
                    <span>User: {u.email}</span>
                    <ActionButton variant="info" onClick={() => navigate(`/tenants/${u.tenant_id}/users`)}>
                      Open Tenant
                    </ActionButton>
                  </div>
                ))}
                {searchData.widget_keys.map((wk: any) => (
                  <div key={wk.id} className="flex justify-between border-b border-[#e5e7eb] py-2 font-mono">
                    <span>Key: {wk.key_prefix}</span>
                    <StatusChip status={wk.environment} />
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Request / Trace Metadata Lookup (Content Redacted)">
            <form onSubmit={lookupTrace} className="flex gap-2 text-xs">
              <input
                type="text"
                value={traceId}
                onChange={(e) => setTraceId(e.target.value)}
                placeholder="tr_... or request ID"
                className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono"
              />
              <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-2">
                Lookup Trace
              </button>
            </form>
            {traceResult && (
              <pre className="mt-4 rounded-[8px] bg-[#071829] text-[#edfce9] p-3 font-mono text-[11px] overflow-x-auto">
                {JSON.stringify(traceResult, null, 2)}
              </pre>
            )}
          </Panel>
        </div>
      )}

      {activeTab === 'stuck' && stuck && (
        <Panel title="Stuck & Failed Ingestion Jobs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                <th className="py-2">File</th>
                <th className="py-2">Tenant ID</th>
                <th className="py-2">Stage</th>
                <th className="py-2">Error Code</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb]">
              {stuck.stuck_documents.map((d: any) => (
                <tr key={d.document_id}>
                  <td className="py-2">{d.filename}</td>
                  <td className="py-2 font-mono">{d.tenant_id}</td>
                  <td className="py-2"><StatusChip status={d.stage} /></td>
                  <td className="py-2 font-mono">{d.error_code || '—'}</td>
                </tr>
              ))}
              {stuck.stuck_documents.length === 0 && (
                <tr><td colSpan={4} className="py-4 text-[#616161]">No stuck documents in pipeline.</td></tr>
              )}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  );
};
