import React, { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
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
export const SecurityPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [overview, setOverview] = useState<any>(null);
  const [dsarData, setDsarData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [holdForm, setHoldForm] = useState({ tenant_id: '', reason: '' });

  const load = async () => {
    setLoading(true);
    try {
      const [oRes, dRes] = await Promise.all([
        adminApi.get('/admin/security/overview'),
        adminApi.get('/admin/dsar'),
      ]);
      setOverview(oRes.data);
      setDsarData(dRes.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load security & compliance.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const runIsolationProbe = async () => {
    try {
      const res = await adminApi.post('/admin/isolation-tests/run');
      setNotice(`Isolation probe finished: ${res.data.result.toUpperCase()} (${res.data.leaked_records_count} leaks).`);
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Isolation probe failed.');
    }
  };

  const rotateKms = async (tenantId: string) => {
    try {
      const res = await adminApi.post(`/admin/encryption/${tenantId}/rotate`, {
        reason: 'Scheduled KMS key rotation',
      });
      setNotice(`Rotated KMS key ${res.data.kms_key_id} to v${res.data.key_version}.`);
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Key rotation failed.');
    }
  };

  const placeHold = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!holdForm.tenant_id) return;
    await adminApi.post('/admin/legal-holds', {
      tenant_id: holdForm.tenant_id,
      reason: holdForm.reason,
    });
    setNotice('Legal hold placed (blocks deletion and DSAR erasure).');
    setHoldForm({ tenant_id: '', reason: '' });
    await load();
  };

  const releaseHold = async (holdId: string) => {
    await adminApi.post(`/admin/legal-holds/${holdId}/release`, {
      reason: 'Legal review concluded — releasing hold',
    });
    setNotice('Legal hold released.');
    await load();
  };

  if (loading && !overview) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Security, Isolation & Compliance"
        subtitle="Cross-tenant canary probes, KMS/BYOK encryption posture, PII redaction defaults, DSAR queue, legal holds, and SOC 2 / GDPR / HIPAA controls."
        actions={
          canWrite('security_compliance') ? (
            <button
              type="button"
              onClick={runIsolationProbe}
              className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#003c33] hover:bg-[#17171c] text-white px-4 py-1.5 text-xs font-medium"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Run Isolation Probe</span>
            </button>
          ) : null
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {overview && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
            <StatTile label="Isolation Pass Rate" value={`${overview.kpis.isolation_pass_rate_pct}%`} tone="good" />
            <StatTile label="KMS Encrypted" value={`${overview.kpis.tenants_with_kms_pct}%`} tone="good" />
            <StatTile label="Controls Passing" value={`${overview.kpis.controls_passing_pct}%`} tone="good" />
            <StatTile label="Open Findings" value={overview.kpis.open_findings_count} />
            <StatTile label="Legal Holds" value={overview.kpis.active_legal_holds} />
            <StatTile label="Open DSARs" value={overview.kpis.open_dsars} />
          </div>

          <Panel title="Tenant Isolation & KMS Encryption Posture">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                    <th className="py-2">Tenant</th>
                    <th className="py-2">Isolation Tier</th>
                    <th className="py-2">Residency</th>
                    <th className="py-2">KMS Key</th>
                    <th className="py-2">Status</th>
                    <th className="py-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                  {overview.isolation_posture.map((p: any) => (
                    <tr key={p.tenant_id}>
                      <td className="py-2.5 font-medium">{p.tenant_name}</td>
                      <td className="py-2.5 font-mono">{p.isolation_tier}</td>
                      <td className="py-2.5 font-mono">{p.data_residency}</td>
                      <td className="py-2.5 font-mono">{p.kms_key_id} (v{p.key_version})</td>
                      <td className="py-2.5"><StatusChip status={p.encryption_status} /></td>
                      <td className="py-2.5 text-right">
                        {canWrite('security_compliance') && (
                          <ActionButton variant="info" onClick={() => rotateKms(p.tenant_id)}>
                            Rotate KMS Key
                          </ActionButton>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <Panel title="Recent Isolation Probe Runs">
              <div className="space-y-2 text-xs">
                {overview.isolation_runs.map((r: any) => (
                  <div key={r.run_id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                    <div>
                      <div className="font-mono">{r.scenario}</div>
                      <div className="text-[#616161]">trace={r.trace_id} · leaked={r.leaked_records_count}</div>
                    </div>
                    <StatusChip status={r.result} />
                  </div>
                ))}
                {overview.isolation_runs.length === 0 && (
                  <p className="text-[#616161]">No probe runs yet. Click Run Isolation Probe to verify boundary isolation.</p>
                )}
              </div>
            </Panel>

            <Panel title="Compliance Controls & Sub-Processors">
              <div className="space-y-2 text-xs">
                {overview.controls.map((c: any) => (
                  <div key={c.control_id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                    <div>
                      <span className="font-mono font-medium mr-2">{c.control_id} ({c.framework})</span>
                      <span>{c.title}</span>
                    </div>
                    <StatusChip status={c.status} />
                  </div>
                ))}
              </div>
            </Panel>
          </div>
        </>
      )}

      {dsarData && (
        <Panel title="Legal Holds Register">
          <div className="space-y-4 text-xs">
            {canWrite('security_compliance') && overview && (
              <form onSubmit={placeHold} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <select
                  required
                  value={holdForm.tenant_id}
                  onChange={(e) => setHoldForm({ ...holdForm, tenant_id: e.target.value })}
                  className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
                >
                  <option value="">Select tenant...</option>
                  {overview.isolation_posture.map((p: any) => (
                    <option key={p.tenant_id} value={p.tenant_id}>{p.tenant_name}</option>
                  ))}
                </select>
                <input
                  type="text"
                  required
                  minLength={4}
                  placeholder="Matter / legal hold reason"
                  value={holdForm.reason}
                  onChange={(e) => setHoldForm({ ...holdForm, reason: e.target.value })}
                  className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
                />
                <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-2 font-medium">
                  Place Legal Hold
                </button>
              </form>
            )}
            <div className="space-y-2">
              {dsarData.legal_holds.map((h: any) => (
                <div key={h.hold_id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                  <div>
                    <span className="font-mono">{h.tenant_id}</span> — {h.reason}
                  </div>
                  {h.released_at ? (
                    <StatusChip status="released" />
                  ) : (
                    canWrite('security_compliance') && (
                      <ActionButton variant="neutral" onClick={() => releaseHold(h.hold_id)}>
                        Release Hold
                      </ActionButton>
                    )
                  )}
                </div>
              ))}
            </div>
          </div>
        </Panel>
      )}
    </div>
  );
};
