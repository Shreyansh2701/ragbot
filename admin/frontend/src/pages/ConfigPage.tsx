import React, { useEffect, useState } from 'react';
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
export const ConfigPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [subTab, setSubTab] = useState<'models' | 'templates' | 'creds' | 'flags' | 'maint'>('models');
  const [models, setModels] = useState<any[]>([]);
  const [deprecatedTenants, setDeprecatedTenants] = useState(0);
  const [templates, setTemplates] = useState<any[]>([]);
  const [creds, setCreds] = useState<any[]>([]);
  const [flags, setFlags] = useState<any[]>([]);
  const [flagHistory, setFlagHistory] = useState<any[]>([]);
  const [maint, setMaint] = useState<any>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [maintMsg, setMaintMsg] = useState('Scheduled maintenance in progress.');
  const [maintEnabled, setMaintEnabled] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [m, t, c, f, mn] = await Promise.all([
        adminApi.get('/admin/models'),
        adminApi.get('/admin/pipeline-templates'),
        adminApi.get('/admin/credentials'),
        adminApi.get('/admin/feature-flags'),
        adminApi.get('/admin/maintenance'),
      ]);
      setModels(m.data.items);
      setDeprecatedTenants(m.data.tenants_on_deprecated_count);
      setTemplates(t.data.items);
      setCreds(c.data.items);
      setFlags(f.data.items);
      setFlagHistory(f.data.history);
      setMaint(mn.data);
      const globalWin = mn.data.maintenance_windows?.[0];
      if (globalWin) {
        setMaintEnabled(globalWin.enabled);
        setMaintMsg(globalWin.message);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load platform config.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const migrateDeprecated = async () => {
    const res = await adminApi.post('/admin/models/migrate', {
      from_model_id: 'mixtral-8x7b-32768',
      to_model_id: 'llama-3.3-70b-versatile',
      reason: 'Migrate deprecated Mixtral KBs to Llama 3.3 70B',
    });
    setNotice(`Migrated ${res.data.migrated_kbs} KB(s). Estimated re-index cost: $${res.data.estimated_reindex_cost_usd}.`);
    await load();
  };

  const publishVersion = async (versionId: string, canary = 100) => {
    await adminApi.post(`/admin/pipeline-templates/versions/${versionId}/publish?canary_percent=${canary}`, {
      reason: canary < 100 ? `Canary rollout ${canary}%` : 'Full production publish',
    });
    setNotice(canary < 100 ? `Canary ${canary}% active.` : 'Template version published.');
    await load();
  };

  const rollbackTemplate = async (templateId: string) => {
    try {
      const res = await adminApi.post(`/admin/pipeline-templates/${templateId}/rollback`, {
        reason: 'Operator triggered instant rollback',
      });
      setNotice(`Rolled back to version ${res.data.rolled_back_to_version}.`);
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Rollback unavailable.');
    }
  };

  const rotateCred = async (credId: string) => {
    try {
      const res = await adminApi.post(`/admin/credentials/${credId}/rotate`, {
        reason: 'Scheduled provider credential rotation',
      });
      setNotice(
        res.data?.approval_id
          ? `Credential rotation queued for peer approval (${res.data.approval_id}).`
          : `Provider credential rotated immediately (${res.data?.credential_id || credId}).`
      );
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Rotation request failed.');
    }
  };

  const testCred = async (credId: string) => {
    const res = await adminApi.post(`/admin/credentials/${credId}/test`);
    setNotice(`Provider '${res.data.provider}' connection check: ${res.data.status}.`);
    await load();
  };

  const toggleFlag = async (flag: any) => {
    await adminApi.put('/admin/feature-flags', {
      key: flag.key,
      default_state: !flag.default_state,
      is_kill_switch: flag.is_kill_switch,
      targeting_mode: flag.targeting_mode,
      targeting: flag.targeting || {},
      reason: `Toggled flag ${flag.key} to ${!flag.default_state}`,
    });
    setNotice(`Feature flag '${flag.key}' updated.`);
    await load();
  };

  const saveMaintenance = async (e: React.FormEvent) => {
    e.preventDefault();
    await adminApi.put('/admin/maintenance', {
      scope: 'global',
      mode: 'read_only',
      enabled: maintEnabled,
      message: maintMsg,
      reason: 'Updated global maintenance mode from config desk',
    });
    setNotice(`Maintenance mode ${maintEnabled ? 'ENABLED' : 'disabled'}.`);
    await load();
  };

  if (loading && !maint) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Platform Configuration"
        subtitle="Versioned model catalog, RAG pipeline templates, secret-pointer credentials, feature flags, and maintenance controls."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      <div className="flex flex-wrap gap-2">
        {[
          { id: 'models', label: 'Model Catalog' },
          { id: 'templates', label: 'Pipeline Templates' },
          { id: 'creds', label: 'Provider Credentials' },
          { id: 'flags', label: 'Feature Flags' },
          { id: 'maint', label: 'Maintenance & Limits' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setSubTab(t.id as any)}
            className={pillTabClass(subTab === t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {subTab === 'models' && (
        <Panel
          title={`Model Catalog (${deprecatedTenants} tenants on deprecated models)`}
          actions={
            canWrite('config') ? (
              <button
                type="button"
                onClick={migrateDeprecated}
                className="rounded-[30px] border border-[#d9d9dd] px-3 py-1 text-xs hover:border-[#17171c]"
              >
                Bulk-Migrate Mixtral → Llama 3.3
              </button>
            ) : null
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Model ID</th>
                  <th className="py-2">Provider / Type</th>
                  <th className="py-2">Status</th>
                  <th className="py-2 text-right">Context</th>
                  <th className="py-2 text-right">In / Out $/1M</th>
                  <th className="py-2">Compliance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {models.map((m) => (
                  <tr key={m.model_id}>
                    <td className="py-2.5 font-mono">{m.model_id}</td>
                    <td className="py-2.5">{m.provider} · {m.model_type}</td>
                    <td className="py-2.5"><StatusChip status={m.status} /></td>
                    <td className="py-2.5 text-right font-mono">{m.context_window}</td>
                    <td className="py-2.5 text-right font-mono">${m.input_price_per_1m} / ${m.output_price_per_1m}</td>
                    <td className="py-2.5 space-x-1">
                      {m.hipaa_eligible && <StatusChip status="HIPAA" />}
                      {m.zero_retention && <StatusChip status="zero-retention" />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {subTab === 'templates' && (
        <div className="space-y-4">
          {templates.map((tpl) => (
            <Panel
              key={tpl.id}
              title={tpl.name}
              actions={
                canWrite('config') ? (
                  <button
                    type="button"
                    onClick={() => rollbackTemplate(tpl.id)}
                    className="rounded-[30px] border border-[#d9d9dd] px-3 py-1 text-xs"
                  >
                    Instant Rollback
                  </button>
                ) : null
              }
            >
              <div className="space-y-3 text-xs">
                <p className="text-[#616161]">{tpl.description}</p>
                {tpl.versions.map((v: any) => (
                  <div key={v.id} className="rounded-[8px] border border-[#d9d9dd] dark:border-[#363640] p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-medium">v{v.version_number}</span>
                        <StatusChip status={v.status} />
                        <span className="text-[#616161]">{v.changelog}</span>
                      </div>
                      {canWrite('config') && v.status !== 'published' && (
                        <div className="flex gap-1.5">
                          <ActionButton variant="info" onClick={() => publishVersion(v.id, 10)}>
                            Canary 10%
                          </ActionButton>
                          <ActionButton variant="positive" onClick={() => publishVersion(v.id, 100)}>
                            Publish 100%
                          </ActionButton>
                        </div>
                      )}
                    </div>
                    <pre className="rounded-[6px] bg-[#071829] text-[#edfce9] p-3 font-mono text-[11px] overflow-x-auto">
                      {JSON.stringify(v.config, null, 2)}
                    </pre>
                  </div>
                ))}
              </div>
            </Panel>
          ))}
        </div>
      )}

      {subTab === 'creds' && (
        <Panel title="Platform Provider Credentials (Secret Manager Pointers Only)">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                <th className="py-2">Provider</th>
                <th className="py-2">Purpose</th>
                <th className="py-2">Secret Pointer</th>
                <th className="py-2">Health</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {creds.map((c) => (
                <tr key={c.credential_id}>
                  <td className="py-2.5 font-medium">{c.provider}</td>
                  <td className="py-2.5 font-mono">{c.purpose}</td>
                  <td className="py-2.5 font-mono">{c.secret_ref}</td>
                  <td className="py-2.5"><StatusChip status={c.last_health_status} /></td>
                  <td className="py-2.5">
                    {canWrite('config') && (
                      <div className="flex justify-end gap-1.5">
                        <ActionButton variant="info" onClick={() => testCred(c.credential_id)}>
                          Test Connection
                        </ActionButton>
                        <ActionButton variant="danger" onClick={() => rotateCred(c.credential_id)}>
                          Rotate (Approval)
                        </ActionButton>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}

      {subTab === 'flags' && (
        <div className="space-y-4">
          <Panel title="Feature Flags & Kill Switches">
            <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] text-xs">
              {flags.map((f) => (
                <div key={f.key} className="py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <code className="font-mono font-medium">{f.key}</code>
                      {f.is_kill_switch && <StatusChip status="kill_switch" />}
                      <StatusChip status={f.targeting_mode} />
                    </div>
                    <p className="text-[#616161] mt-0.5">{f.description}</p>
                  </div>
                  {canWrite('config') ? (
                    <button
                      type="button"
                      onClick={() => toggleFlag(f)}
                      className={`rounded-[30px] px-3.5 py-1 font-mono text-[11px] ${
                        f.default_state ? 'bg-[#003c33] text-white' : 'border border-[#d9d9dd]'
                      }`}
                    >
                      {f.default_state ? 'ON' : 'OFF'}
                    </button>
                  ) : (
                    <StatusChip status={f.default_state ? 'enabled' : 'disabled'} />
                  )}
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="Recent Flag Change History">
            <div className="space-y-1.5 text-xs font-mono">
              {flagHistory.map((h) => (
                <div key={h.id} className="flex justify-between border-b border-[#e5e7eb] pb-1.5">
                  <span>{h.flag_key}: {h.reason}</span>
                  <span className="text-[#616161]">{h.created_at.slice(0, 19)}</span>
                </div>
              ))}
              {flagHistory.length === 0 && <p className="text-[#616161]">No flag mutations recorded yet.</p>}
            </div>
          </Panel>
        </div>
      )}

      {subTab === 'maint' && maint && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Panel title="Global Maintenance Mode">
            <form onSubmit={saveMaintenance} className="space-y-3 text-xs">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={maintEnabled}
                  onChange={(e) => setMaintEnabled(e.target.checked)}
                />
                <span>Enable Read-Only Maintenance Mode</span>
              </label>
              <textarea
                rows={2}
                value={maintMsg}
                onChange={(e) => setMaintMsg(e.target.value)}
                className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
              />
              {canWrite('config') && (
                <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-2 font-medium">
                  Save Maintenance State
                </button>
              )}
            </form>
          </Panel>

          <Panel title="Global Rate Limits & System Settings">
            <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-4 font-mono text-[11px] overflow-x-auto">
              {JSON.stringify({ rate_limits: maint.rate_limits, system_settings: maint.system_settings }, null, 2)}
            </pre>
          </Panel>
        </div>
      )}
    </div>
  );
};
