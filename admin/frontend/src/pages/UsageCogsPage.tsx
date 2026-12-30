import React, { useEffect, useState } from 'react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatTile,
  SuccessBanner,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const UsageCogsPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [usage, setUsage] = useState<any>(null);
  const [cogs, setCogs] = useState<any>(null);
  const [margins, setMargins] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [budgetForm, setBudgetForm] = useState({
    tenant_id: '',
    monthly_cap_usd: 250,
    enforcement_policy: 'throttle',
    reason: '',
  });

  const load = async () => {
    setLoading(true);
    try {
      const uRes = await adminApi.get('/admin/usage');
      setUsage(uRes.data);
      if (uRes.data.include_cogs) {
        const [cRes, mRes] = await Promise.all([adminApi.get('/admin/cogs'), adminApi.get('/admin/margins')]);
        setCogs(cRes.data);
        setMargins(mRes.data.items);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load usage & COGS.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const saveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!budgetForm.tenant_id) return;
    try {
      await adminApi.put(`/admin/tenants/${budgetForm.tenant_id}/budget`, {
        monthly_cap_usd: Number(budgetForm.monthly_cap_usd),
        enforcement_policy: budgetForm.enforcement_policy,
        reason: budgetForm.reason,
      });
      setNotice('Tenant budget & enforcement policy updated.');
      setBudgetForm({ ...budgetForm, reason: '' });
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to update budget.');
    }
  };

  if (loading && !usage) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Usage & COGS"
        subtitle="Cross-tenant metering, provider spend, and budget cap monitoring (never exposed to tenants)."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {usage?.include_cogs && cogs && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatTile label="Total COGS" value={`$${cogs.total_cogs_usd.toFixed(2)}`} />
          <StatTile label="LLM Spend" value={`$${(cogs.by_component.llm || 0).toFixed(2)}`} />
          <StatTile label="Vector DB Spend" value={`$${(cogs.by_component.vector_db || 0).toFixed(2)}`} />
          <StatTile
            label="Global Monthly Cap"
            value={usage.global_budget ? `$${usage.global_budget.monthly_cap_usd}` : '—'}
          />
        </div>
      )}

      {usage && (
        <Panel title="Tenant Usage Monitor">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Tenant</th>
                  <th className="py-2 text-right">Queries</th>
                  <th className="py-2 text-right">Documents</th>
                  <th className="py-2 text-right">Storage MB</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {usage.quota_monitor.map((q: any) => (
                  <tr key={q.tenant_id}>
                    <td className="py-2.5 font-medium">{q.tenant_name}</td>
                    <td className="py-2.5 text-right font-mono tabular-nums">{q.queries_count}</td>
                    <td className="py-2.5 text-right font-mono tabular-nums">{q.documents_count}</td>
                    <td className="py-2.5 text-right font-mono tabular-nums">{q.storage_mb}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {usage?.include_cogs && (
        <>
          <Panel title="Per-Tenant COGS Table">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                    <th className="py-2">Tenant</th>
                    <th className="py-2 text-right">Queries</th>
                    <th className="py-2 text-right">COGS</th>
                    <th className="py-2 text-right">Cost / Query</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                  {margins.map((m) => (
                    <tr key={m.tenant_id}>
                      <td className="py-2.5 font-medium">{m.tenant_name}</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">{m.queries_count}</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">${m.cogs_usd.toFixed(4)}</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">${m.cost_per_query_usd}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          {canWrite('usage_cogs') && usage?.quota_monitor && (
            <Panel title="Set Tenant Budget Cap & Enforcement Policy">
              <form onSubmit={saveBudget} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
                <select
                  required
                  value={budgetForm.tenant_id}
                  onChange={(e) => setBudgetForm({ ...budgetForm, tenant_id: e.target.value })}
                  className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
                >
                  <option value="">Select tenant...</option>
                  {usage.quota_monitor.map((q: any) => (
                    <option key={q.tenant_id} value={q.tenant_id}>{q.tenant_name}</option>
                  ))}
                </select>
                <input
                  type="number"
                  min={0}
                  value={budgetForm.monthly_cap_usd}
                  onChange={(e) => setBudgetForm({ ...budgetForm, monthly_cap_usd: Number(e.target.value) })}
                  className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
                />
                <select
                  value={budgetForm.enforcement_policy}
                  onChange={(e) => setBudgetForm({ ...budgetForm, enforcement_policy: e.target.value })}
                  className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
                >
                  <option value="alert_only">alert_only</option>
                  <option value="throttle">throttle</option>
                  <option value="degrade_model">degrade_model</option>
                  <option value="block">block</option>
                  <option value="allow_overage">allow_overage</option>
                </select>
                <div className="flex gap-2">
                  <input
                    type="text"
                    required
                    minLength={4}
                    placeholder="Reason"
                    value={budgetForm.reason}
                    onChange={(e) => setBudgetForm({ ...budgetForm, reason: e.target.value })}
                    className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
                  />
                  <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-2 font-medium">
                    Save
                  </button>
                </div>
              </form>
            </Panel>
          )}
        </>
      )}
    </div>
  );
};
