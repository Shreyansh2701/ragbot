import React, { useEffect, useState } from 'react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ActionButton,
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatTile,
  StatusChip,
  SuccessBanner,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const ObservabilityPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [health, setHealth] = useState<any>(null);
  const [queues, setQueues] = useState<any[]>([]);
  const [metrics, setMetrics] = useState<any>(null);
  const [alerts, setAlerts] = useState<any>(null);
  const [tenants, setTenants] = useState<any[]>([]);
  const [selectedTenant, setSelectedTenant] = useState('');
  const [logs, setLogs] = useState<any>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [h, q, m, a, t] = await Promise.all([
        adminApi.get('/admin/health'),
        adminApi.get('/admin/queues'),
        adminApi.get('/admin/observability/metrics'),
        adminApi.get('/admin/alerts'),
        adminApi.get('/admin/tenants?page_size=50'),
      ]);
      setHealth(h.data);
      setQueues(q.data.queues);
      setMetrics(m.data);
      setAlerts(a.data);
      setTenants(t.data.items);
      if (!selectedTenant && t.data.items[0]) {
        setSelectedTenant(t.data.items[0].tenant_id);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load observability telemetry.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!selectedTenant) return;
    adminApi
      .get('/admin/observability/logs', { params: { tenant_id: selectedTenant } })
      .then((res) => setLogs(res.data))
      .catch(() => setLogs(null));
  }, [selectedTenant]);

  const queueAction = async (name: string, action: 'pause' | 'resume' | 'drain') => {
    await adminApi.post(`/admin/queues/${name}/pause?action=${action}`, {
      reason: `Operator invoked queue ${action}`,
    });
    setNotice(`Queue '${name}' action '${action}' executed.`);
    await load();
  };

  const triggerFailover = async (providerId: string) => {
    const res = await adminApi.post(`/admin/providers/${providerId}/failover`, {
      reason: 'Manual failover triggered from Infra & Alerts',
    });
    setNotice(`Provider ${res.data.provider} switched to failover (${res.data.failover_target}).`);
    await load();
  };

  if (loading && !health) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Infrastructure, Observability & Alerts"
        subtitle="Live datastore probes, queue controls, manual provider failover, noisy-neighbor detector, and mandatory tenant-filtered redacted logs."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {health && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatTile label="Database" value={health.datastores.database.status} detail={`${health.datastores.database.latency_ms} ms`} tone="good" />
          <StatTile label="Vector DB (Qdrant)" value={health.datastores.vector_db.status} detail={`${health.datastores.vector_db.collections_count} collections`} />
          <StatTile label="Redis Cache" value={health.datastores.redis_cache.enabled ? 'enabled' : 'standby'} />
          <StatTile label="SLO Availability" value={`${health.slo.current_availability_pct}%`} detail={`Error budget ${health.slo.error_budget_remaining_pct}%`} tone="good" />
        </div>
      )}

      {metrics && (
        <Panel title="Latency by RAG Stage & Noisy-Neighbor Detector">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
            <div className="grid grid-cols-3 gap-2 font-mono">
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">Embed: {metrics.stage_latency.embedding_ms}ms</div>
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">Retrieval: {metrics.stage_latency.retrieval_ms}ms</div>
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">LLM TTFT: {metrics.stage_latency.llm_ttft_ms}ms</div>
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">p50: {metrics.stage_latency.p50_total_ms}ms</div>
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">p95: {metrics.stage_latency.p95_total_ms}ms</div>
              <div className="rounded-[6px] border border-[#e5e7eb] p-3">p99: {metrics.stage_latency.p99_total_ms}ms</div>
            </div>
            <div>
              <div className="font-mono text-[10px] uppercase text-[#616161] mb-2">Top Capacity Consumers (24h)</div>
              {metrics.noisy_neighbors.map((n: any) => (
                <div key={n.tenant_id} className="flex justify-between py-1 border-b border-[#e5e7eb]">
                  <span>{n.tenant_name}</span>
                  <span className="font-mono">{n.queries_24h} queries ({n.share_pct}%)</span>
                </div>
              ))}
              {metrics.noisy_neighbors.length === 0 && <p className="text-[#616161]">No 24h query spikes detected.</p>}
            </div>
          </div>
        </Panel>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Panel title="Queues & Worker Pools">
          <div className="space-y-3 text-xs">
            {queues.map((q) => (
              <div key={q.name} className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[#d9d9dd] p-3">
                <div>
                  <div className="font-mono font-medium">{q.name}</div>
                  <div className="text-[#616161]">Depth: {q.depth} · DLQ: {q.dlq_count} · Workers: {q.workers}</div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusChip status={q.paused ? 'paused' : 'active'} />
                  {canWrite('observability') && (
                    <>
                      <ActionButton variant="neutral" onClick={() => queueAction(q.name, q.paused ? 'resume' : 'pause')}>
                        {q.paused ? 'Resume' : 'Pause'}
                      </ActionButton>
                      <ActionButton variant="danger" onClick={() => queueAction(q.name, 'drain')}>
                        Drain
                      </ActionButton>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Panel>

        {health && (
          <Panel title="Model & Infra Providers (Manual Failover)">
            <div className="space-y-2 text-xs">
              {health.providers.map((p: any) => (
                <div key={p.id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                  <div>
                    <span className="font-medium capitalize">{p.provider}</span>{' '}
                    <span className="font-mono text-[#616161]">({p.service_type} · {p.region})</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusChip status={p.status} />
                    {canWrite('observability') && (
                      <ActionButton variant="danger" onClick={() => triggerFailover(p.id)}>
                        Failover
                      </ActionButton>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        )}
      </div>

      {/* Mandatory Tenant-Filtered Logs Explorer */}
      <Panel
        title="Redacted Logs & Traces Explorer (Mandatory Tenant Filter)"
        actions={
          <select
            value={selectedTenant}
            onChange={(e) => setSelectedTenant(e.target.value)}
            className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-1 text-xs"
          >
            {tenants.map((t) => (
              <option key={t.tenant_id} value={t.tenant_id}>{t.name}</option>
            ))}
          </select>
        }
      >
        {logs ? (
          <div className="text-xs space-y-2 font-mono">
            {logs.logs.length === 0 && logs.traces.length === 0 ? (
              <p className="font-sans text-[#616161]">No redacted log or trace entries recorded for this tenant.</p>
            ) : (
              logs.traces.map((tr: any) => (
                <div key={tr.trace_id} className="flex justify-between border-b border-[#e5e7eb] py-1.5">
                  <span>{tr.trace_id} · {tr.model_id} · chunks={tr.retrieval_count}</span>
                  <span>{tr.total_ms}ms</span>
                </div>
              ))
            )}
          </div>
        ) : (
          <p className="text-xs text-[#616161]">Select a tenant to inspect redacted logs and timings.</p>
        )}
      </Panel>

      {alerts && (
        <Panel title="Alert Rules">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-xs">
            {alerts.rules.map((r: any) => (
              <div key={r.id} className="rounded-[6px] border border-[#d9d9dd] dark:border-[#363640] p-3">
                <div className="flex justify-between items-center">
                  <span className="font-medium">{r.name}</span>
                  <StatusChip status={r.severity} />
                </div>
                <div className="mt-1 font-mono text-[11px] text-[#616161]">
                  {r.metric} {r.condition} {r.threshold} → {r.routing}
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
};
