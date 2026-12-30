import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, CheckCircle2, RefreshCw } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatTile,
  StatusChip,
  formatUsdCents,
} from '../components/Primitives';

interface OverviewData {
  period_days: number;
  business_strip: {
    total_tenants: number;
    active_tenants: number;
    suspended_tenants: number;
  };
  platform_strip: {
    queries_24h: number;
    p95_latency_ms: number;
    error_rate_pct: number;
    ingestion_backlog: number;
    failed_documents: number;
    total_kbs: number;
    availability_vs_slo_pct: number;
    providers: Array<{ provider: string; region: string; service_type: string; status: string; p95_latency_ms: number }>;
  };
  cost_strip: {
    cogs_month_cents: number;
    projected_month_end_cents: number;
  } | null;
  needs_attention: {
    failed_provisioning_count: number;
    failing_connectors_count: number;
    open_critical_alerts: Array<{ id: string; title: string; service: string; triggered_at: string }>;
    pending_approvals: number;
    pending_break_glass: number;
  };
  charts: {
    daily: Array<{ date: string; queries: number; signups: number; cogs_usd: number | null }>;
  };
  incident_banner: {
    incidents: Array<{ id: string; title: string; severity: string; status: string }>;
    maintenance: Array<{ id: string; scope: string; mode: string; message: string }>;
  };
}

export const OverviewPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const navigate = useNavigate();
  const [days, setDays] = useState(30);
  const [data, setData] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (windowDays = days) => {
    setLoading(true);
    setError(null);
    try {
      const res = await adminApi.get<OverviewData>('/admin/overview', { params: { days: windowDays } });
      setData(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load overview metrics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(days);
  }, [days]);

  const acknowledgeAlert = async (alertId: string) => {
    try {
      await adminApi.post(`/admin/alerts/${alertId}/acknowledge`);
      await load(days);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not acknowledge alert.');
    }
  };

  if (loading && !data) {
    return (
      <div className="space-y-6">
        <PageHeader title="Platform Overview" subtitle="Cross-tenant commercial and operational posture." />
        <LoadingSkeleton rows={6} />
      </div>
    );
  }

  const maxQueries = Math.max(1, ...(data?.charts.daily.map((d) => d.queries) || [1]));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform Overview"
        subtitle="Cross-tenant business health, RAG pipeline telemetry, unit economics, and pending governance gates."
        actions={
          <>
            <div className="inline-flex rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] p-0.5 bg-white dark:bg-[#1b1b22]">
              {[7, 30, 90].map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDays(d)}
                  className={`rounded-[30px] px-3 py-1 font-mono text-[11px] transition-colors ${
                    days === d
                      ? 'bg-[#17171c] text-white dark:bg-[#003c33] dark:text-[#edfce9] font-medium'
                      : 'text-[#616161] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white'
                  }`}
                >
                  {d}d
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => load(days)}
              className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] px-3.5 py-1.5 text-xs hover:border-[#17171c]"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh</span>
            </button>
          </>
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />

      {/* Active Incidents / Maintenance Banner */}
      {data &&
        (data.incident_banner.incidents.length > 0 || data.incident_banner.maintenance.length > 0) && (
          <div className="rounded-[8px] border border-[#b30000]/40 bg-[#fff5f5] dark:bg-[#b30000]/15 p-4 space-y-2">
            {data.incident_banner.incidents.map((inc) => (
              <div key={inc.id} className="flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-[#b30000] dark:text-[#ffad9b]">
                  <AlertTriangle className="w-4 h-4" />
                  <span className="font-medium">{inc.title}</span>
                  <StatusChip status={inc.severity} />
                  <StatusChip status={inc.status} />
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/observability')}
                  className="text-[#1863dc] hover:underline"
                >
                  Open Incident
                </button>
              </div>
            ))}
            {data.incident_banner.maintenance.map((m) => (
              <div key={m.id} className="flex items-center gap-2 text-xs text-[#212121] dark:text-[#f2f2f2]">
                <StatusChip status={m.mode} />
                <span>
                  Maintenance ({m.scope}): {m.message}
                </span>
              </div>
            ))}
          </div>
        )}

      {data && (
        <>
          {/* Tenant Strip */}
          <div className="space-y-2">
            <h2 className="text-xs font-mono uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f]">
              Tenant Fleet
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <StatTile label="Total Tenants" value={data.business_strip.total_tenants} onClick={() => navigate('/tenants')} />
              <StatTile label="Active Tenants" value={data.business_strip.active_tenants} tone="good" onClick={() => navigate('/tenants?status=active')} />
              <StatTile
                label="Suspended Tenants"
                value={data.business_strip.suspended_tenants}
                tone={data.business_strip.suspended_tenants > 0 ? 'warn' : 'default'}
                onClick={() => navigate('/tenants?status=suspended')}
              />
            </div>
          </div>

          {/* Platform Strip */}
          <div className="space-y-2">
            <h2 className="text-xs font-mono uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f]">
              Platform Strip
            </h2>
            <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
              <StatTile label="Queries (24h)" value={data.platform_strip.queries_24h} />
              <StatTile label="p95 Latency" value={`${data.platform_strip.p95_latency_ms} ms`} onClick={() => navigate('/observability')} />
              <StatTile label="5xx Error Rate" value={`${data.platform_strip.error_rate_pct}%`} />
              <StatTile label="Ingestion Backlog" value={data.platform_strip.ingestion_backlog} detail={`${data.platform_strip.failed_documents} failed docs`} onClick={() => navigate('/kb-ops')} />
              <StatTile label="Availability vs SLO" value={`${data.platform_strip.availability_vs_slo_pct}%`} tone="good" />
              <StatTile label="Knowledge Bases" value={data.platform_strip.total_kbs} onClick={() => navigate('/kb-ops')} />
            </div>
          </div>

          {/* Cost Strip (omitted for roles without COGS visibility) */}
          {data.cost_strip && (
            <div className="space-y-2">
              <h2 className="text-xs font-mono uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f]">
                Cost Strip (Staff Only)
              </h2>
              <div className="grid grid-cols-2 gap-3">
                <StatTile label="COGS (Month)" value={formatUsdCents(data.cost_strip.cogs_month_cents)} onClick={() => navigate('/usage-cogs')} />
                <StatTile label="Projected Month-End" value={formatUsdCents(data.cost_strip.projected_month_end_cents)} />
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Needs Attention */}
            <Panel title="Needs Attention" className="lg:col-span-5">
              <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] text-sm">
                <button
                  type="button"
                  onClick={() => navigate('/audit')}
                  className="w-full py-2.5 flex items-center justify-between hover:text-[#1863dc]"
                >
                  <span>Pending Two-Person Approvals</span>
                  <span className="inline-flex items-center gap-2 font-mono">
                    <StatusChip status={String(data.needs_attention.pending_approvals)} />
                    <ArrowRight className="w-3.5 h-3.5" />
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => navigate('/audit')}
                  className="w-full py-2.5 flex items-center justify-between hover:text-[#1863dc]"
                >
                  <span>Pending Break-Glass Requests</span>
                  <span className="inline-flex items-center gap-2 font-mono">
                    <StatusChip status={String(data.needs_attention.pending_break_glass)} />
                    <ArrowRight className="w-3.5 h-3.5" />
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => navigate('/kb-ops')}
                  className="w-full py-2.5 flex items-center justify-between hover:text-[#1863dc]"
                >
                  <span>Failing Connectors / Provisioning</span>
                  <span className="font-mono">
                    {data.needs_attention.failing_connectors_count + data.needs_attention.failed_provisioning_count}
                  </span>
                </button>
              </div>

              {data.needs_attention.open_critical_alerts.length > 0 ? (
                <div className="mt-4 pt-3 border-t border-[#e5e7eb] dark:border-[#2c2c35] space-y-2">
                  <div className="font-mono text-[11px] uppercase text-[#b30000]">Open Critical Alerts</div>
                  {data.needs_attention.open_critical_alerts.map((al) => (
                    <div key={al.id} className="flex items-center justify-between gap-2 text-xs rounded-[6px] border border-[#b30000]/30 bg-[#fff5f5] dark:bg-[#b30000]/15 p-2.5">
                      <span>{al.title}</span>
                      {canWrite('observability') && (
                        <button
                          type="button"
                          onClick={() => acknowledgeAlert(al.id)}
                          className="rounded-[30px] bg-[#17171c] text-white px-2.5 py-0.5 text-[11px]"
                        >
                          Ack
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="mt-4 pt-3 border-t border-[#e5e7eb] dark:border-[#2c2c35] flex items-center gap-2 text-xs text-[#003c33] dark:text-[#edfce9]">
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Zero open critical platform alerts.</span>
                </div>
              )}
            </Panel>

            {/* 7-Day Activity & Provider Lights */}
            <Panel title="7-Day Query & Signup Volume" className="lg:col-span-7">
              <div className="space-y-4">
                <div className="grid grid-cols-7 gap-2 items-end h-36 pt-4">
                  {data.charts.daily.map((day) => {
                    const barPct = Math.max(8, Math.round((day.queries / maxQueries) * 100));
                    return (
                      <div key={day.date} className="flex flex-col items-center gap-1.5 h-full justify-end">
                        <span className="font-mono text-[10px] text-[#616161] tabular-nums">{day.queries}</span>
                        <div
                          className="w-full max-w-[36px] rounded-t-[4px] bg-[#003c33] dark:bg-[#489688] transition-all"
                          style={{ height: `${barPct}%` }}
                          title={`${day.date}: ${day.queries} queries, ${day.signups} signups`}
                        />
                        <span className="font-mono text-[10px] text-[#616161]">{day.date.slice(5)}</span>
                      </div>
                    );
                  })}
                </div>

                <div className="pt-3 border-t border-[#e5e7eb] dark:border-[#2c2c35]">
                  <div className="font-mono text-[10px] uppercase tracking-[0.04em] text-[#616161] mb-2">
                    Provider Status Lights
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {data.platform_strip.providers.map((p) => (
                      <div
                        key={`${p.provider}-${p.region}`}
                        className="inline-flex items-center gap-2 rounded-[8px] border border-[#d9d9dd] dark:border-[#363640] px-3 py-1.5 text-xs"
                      >
                        <span className="font-medium capitalize">{p.provider}</span>
                        <span className="font-mono text-[10px] text-[#616161]">{p.service_type}</span>
                        <StatusChip status={p.status} />
                        <span className="font-mono text-[11px] tabular-nums">{p.p95_latency_ms}ms</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
};
