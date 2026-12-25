import React, { useEffect, useState } from 'react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import { ActionButton, ErrorBanner, LoadingSkeleton, PageHeader, Panel, StatusChip, SuccessBanner } from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const AbuseFraudPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [blockForm, setBlockForm] = useState({ entry_type: 'domain', value: '', reason: '' });

  const load = async () => {
    setLoading(true);
    try {
      const res = await adminApi.get('/admin/abuse');
      setData(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load abuse & fraud queue.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const addBlock = async (e: React.FormEvent) => {
    e.preventDefault();
    await adminApi.post('/admin/abuse/blocklist', blockForm);
    setNotice(`Added '${blockForm.value}' to ${blockForm.entry_type} blocklist.`);
    setBlockForm({ entry_type: 'domain', value: '', reason: '' });
    await load();
  };

  const removeBlock = async (id: string) => {
    await adminApi.delete(`/admin/abuse/blocklist/${id}`);
    await load();
  };

  const resolveFlag = async (id: string, status: 'cleared' | 'actioned') => {
    await adminApi.post(`/admin/abuse/flags/${id}/resolve`, {
      status,
      resolution: `Marked ${status} by trust & safety reviewer`,
    });
    setNotice(`Abuse flag ${status}.`);
    await load();
  };

  if (loading && !data) return <LoadingSkeleton rows={5} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Abuse & Fraud"
        subtitle="Signup risk queue, usage abuse signals, metadata-only moderation flags, and blocklists."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Panel title="Abuse & Risk Queue">
            <div className="space-y-2 text-xs">
              {data.flags.map((f: any) => (
                <div key={f.abuse_flag_id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                  <div>
                    <span className="font-mono font-medium">score={f.risk_score}</span> · {f.type} · {f.tenant_id}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusChip status={f.status} />
                    {canWrite('abuse_fraud') && f.status === 'open' && (
                      <>
                        <ActionButton variant="positive" onClick={() => resolveFlag(f.abuse_flag_id, 'cleared')}>Clear</ActionButton>
                        <ActionButton variant="danger" onClick={() => resolveFlag(f.abuse_flag_id, 'actioned')}>Action</ActionButton>
                      </>
                    )}
                  </div>
                </div>
              ))}
              {data.flags.length === 0 && <p className="text-[#616161]">No open abuse or signup risk flags.</p>}
            </div>
          </Panel>

          <Panel title="Blocklist Manager (Emails, Domains, IPs, Origins)">
            <div className="space-y-4 text-xs">
              {canWrite('abuse_fraud') && (
                <form onSubmit={addBlock} className="space-y-2.5">
                  <div className="flex flex-col sm:flex-row gap-2">
                    <select
                      aria-label="Blocklist entry type"
                      value={blockForm.entry_type}
                      onChange={(e) => setBlockForm({ ...blockForm, entry_type: e.target.value })}
                      className="sm:w-36 shrink-0 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2 text-[#17171c] dark:text-[#f2f2f2] focus:outline-none focus:ring-2 focus:ring-[#003c33]/25 dark:focus:ring-[#489688]/40"
                    >
                      <option value="email">email</option>
                      <option value="domain">domain</option>
                      <option value="ip">ip</option>
                      <option value="widget_origin">widget_origin</option>
                    </select>
                    <input
                      type="text"
                      required
                      aria-label="Blocklist value"
                      placeholder="spam-domain.com"
                      value={blockForm.value}
                      onChange={(e) => setBlockForm({ ...blockForm, value: e.target.value })}
                      className="min-w-0 flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-[#17171c] dark:text-[#f2f2f2] placeholder:text-[#75758a] focus:outline-none focus:ring-2 focus:ring-[#003c33]/25 dark:focus:ring-[#489688]/40"
                    />
                  </div>
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      required
                      minLength={4}
                      aria-label="Blocklist reason"
                      placeholder="Reason"
                      value={blockForm.reason}
                      onChange={(e) => setBlockForm({ ...blockForm, reason: e.target.value })}
                      className="min-w-0 flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-[#17171c] dark:text-[#f2f2f2] placeholder:text-[#75758a] focus:outline-none focus:ring-2 focus:ring-[#003c33]/25 dark:focus:ring-[#489688]/40"
                    />
                    <button
                      type="submit"
                      className="shrink-0 whitespace-nowrap rounded-[32px] border border-transparent bg-[#17171c] hover:bg-[#003c33] dark:bg-[#003c33] dark:hover:bg-[#065246] dark:text-[#edfce9] text-white font-medium px-5 py-2 transition-colors focus:outline-none focus:ring-2 focus:ring-[#003c33]/40"
                    >
                      Block
                    </button>
                  </div>
                </form>
              )}
              <div className="space-y-1.5">
                {data.blocklist.map((b: any) => (
                  <div key={b.id} className="flex items-center justify-between border-b border-[#e5e7eb] py-1.5 font-mono">
                    <span>[{b.type}] {b.value} — <span className="font-sans text-[#616161]">{b.reason}</span></span>
                    {canWrite('abuse_fraud') && (
                      <ActionButton variant="danger" onClick={() => removeBlock(b.id)}>Remove</ActionButton>
                    )}
                  </div>
                ))}
                {data.blocklist.length === 0 && <p className="text-[#616161]">No active blocklist entries.</p>}
              </div>
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
};
