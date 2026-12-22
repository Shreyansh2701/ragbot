import React, { useEffect, useState } from 'react';
import { adminApi } from '../api/client';
import { ErrorBanner, LoadingSkeleton, PageHeader, Panel, StatTile } from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const AnalyticsPage: React.FC = () => {
  const [funnel, setFunnel] = useState<any>(null);
  const [cohorts, setCohorts] = useState<any[]>([]);
  const [adoption, setAdoption] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      adminApi.get('/admin/analytics/funnel'),
      adminApi.get('/admin/analytics/cohorts'),
      adminApi.get('/admin/analytics/adoption'),
    ])
      .then(([f, c, a]) => {
        setFunnel(f.data);
        setCohorts(c.data.items);
        setAdoption(a.data);
      })
      .catch((err) => setError(err?.response?.data?.detail || 'Failed to load product analytics.'))
      .finally(() => setLoading(false));
  }, []);

  if (loading && !funnel) return <LoadingSkeleton rows={6} />;

  const maxStep = Math.max(1, ...(funnel?.steps?.map((s: any) => s.count) || [1]));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Product Analytics"
        subtitle="Activation funnel, cohort retention, feature adoption, and customer error trends."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />

      {funnel && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <StatTile label="Activation Rate" value={`${funnel.activation_rate_pct}%`} tone="good" />
          <StatTile label="Weekly Active Tenants" value={funnel.weekly_active_tenants} />
          <StatTile label="Platform NPS" value={adoption?.nps_score !== null && adoption?.nps_score !== undefined ? adoption.nps_score : '—'} />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {funnel && (
          <Panel title="Activation Funnel">
            <div className="space-y-3 text-xs">
              {funnel.steps.map((s: any) => {
                const width = Math.max(4, Math.round((s.count / maxStep) * 100));
                return (
                  <div key={s.stage} className="space-y-1">
                    <div className="flex justify-between">
                      <span>{s.stage}</span>
                      <span className="font-mono tabular-nums">{s.count}</span>
                    </div>
                    <div className="h-2 rounded-full bg-[#eeece7] dark:bg-[#222229] overflow-hidden">
                      <div className="h-full bg-[#003c33] dark:bg-[#489688]" style={{ width: `${width}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </Panel>
        )}

        {adoption && (
          <Panel title="Feature Adoption">
            <div className="space-y-4 text-xs">
              <div className="space-y-2">
                {adoption.feature_adoption.map((fa: any) => (
                  <div key={fa.feature} className="flex justify-between border-b border-[#e5e7eb] py-1.5">
                    <span>{fa.feature}</span>
                    <span className="font-mono tabular-nums">{fa.tenants} tenants ({fa.pct}%)</span>
                  </div>
                ))}
              </div>
            </div>
          </Panel>
        )}
      </div>

      <Panel title="Retention Cohorts">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
              <th className="py-2">Signup Month</th>
              <th className="py-2 text-right">Size</th>
              <th className="py-2 text-right">M1</th>
              <th className="py-2 text-right">M2</th>
              <th className="py-2 text-right">M3</th>
              <th className="py-2 text-right">M6</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e5e7eb]">
            {cohorts.map((c) => (
              <tr key={c.signup_month} className="font-mono tabular-nums">
                <td className="py-2">{c.signup_month}</td>
                <td className="py-2 text-right">{c.cohort_size}</td>
                <td className="py-2 text-right">{c.m1_retained_pct}%</td>
                <td className="py-2 text-right">{c.m2_retained_pct}%</td>
                <td className="py-2 text-right">{c.m3_retained_pct}%</td>
                <td className="py-2 text-right">{c.m6_retained_pct}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
};
