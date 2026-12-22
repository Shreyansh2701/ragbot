import React, { useEffect, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ActionButton,
  ConfirmActionModal,
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatTile,
  StatusChip,
  SuccessBanner,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const KeysWebhooksPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [keysData, setKeysData] = useState<any>(null);
  const [webhooks, setWebhooks] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [emergencyOpen, setEmergencyOpen] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [k, w] = await Promise.all([adminApi.get('/admin/keys'), adminApi.get('/admin/webhooks')]);
      setKeysData(k.data);
      setWebhooks(w.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load keys and webhooks.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const revokeSingle = async (keyId: string) => {
    await adminApi.post(`/admin/keys/${keyId}/revoke`, { reason: 'Revoked from Super Admin key registry' });
    setNotice('Widget key revoked immediately.');
    await load();
  };

  const confirmEmergencyRevoke = async (payload: { reason: string; confirmation_phrase?: string }) => {
    const res = await adminApi.post('/admin/keys/revoke-all', payload);
    setNotice(
      res.data?.approval_id
        ? `Global emergency key revoke queued for peer approval (${res.data.approval_id}).`
        : `Global emergency key revoke executed (${res.data?.revoked_widget_keys ?? 0} keys revoked).`
    );
    await load();
  };

  const replayDelivery = async (id: string) => {
    await adminApi.post(`/admin/webhook-deliveries/${id}/replay`, { reason: 'Manual delivery replay' });
    setNotice('Webhook delivery replayed.');
    await load();
  };

  if (loading && !keysData) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="API Keys & Webhooks"
        subtitle="Metadata-only widget & server key registry (prefixes only — secrets never stored or displayed) and webhook deliveries."
        actions={
          canWrite('keys_webhooks') ? (
            <button
              type="button"
              onClick={() => setEmergencyOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#b30000] text-white px-4 py-1.5 text-xs font-medium"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              <span>Global Emergency Revoke</span>
            </button>
          ) : null
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {keysData && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <StatTile label="Total Widget Keys" value={keysData.kpis.total_widget_keys} />
            <StatTile label="Active Keys" value={keysData.kpis.active_keys} tone="good" />
            <StatTile
              label="No Origin Restriction"
              value={keysData.kpis.keys_without_origin_restriction}
              tone={keysData.kpis.keys_without_origin_restriction > 0 ? 'warn' : 'default'}
            />
          </div>

          <Panel title="Cross-Tenant Widget Key Registry (Metadata Only)">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                    <th className="py-2">Prefix</th>
                    <th className="py-2">Tenant / KB</th>
                    <th className="py-2">Env</th>
                    <th className="py-2">Origins</th>
                    <th className="py-2">Status</th>
                    <th className="py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                  {keysData.items.map((k: any) => (
                    <tr key={k.key_id}>
                      <td className="py-2.5 font-mono">{k.prefix}</td>
                      <td className="py-2.5">{k.tenant_name} · {k.kb_name}</td>
                      <td className="py-2.5"><StatusChip status={k.environment} /></td>
                      <td className="py-2.5 font-mono text-[11px]">
                        {k.allowed_origins ? k.allowed_origins.join(', ') : 'Any origin'}
                      </td>
                      <td className="py-2.5"><StatusChip status={k.status} /></td>
                      <td className="py-2.5 text-right">
                        {canWrite('keys_webhooks') && k.status === 'active' && (
                          <ActionButton variant="danger" onClick={() => revokeSingle(k.key_id)}>
                            Revoke
                          </ActionButton>
                        )}
                      </td>
                    </tr>
                  ))}
                  {keysData.items.length === 0 && (
                    <tr><td colSpan={6} className="py-6 text-center text-[#616161]">No widget keys created yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}

      {webhooks && (
        <Panel title="Webhook Endpoints & Deliveries">
          <div className="space-y-2 text-xs">
            {webhooks.deliveries.map((d: any) => (
              <div key={d.delivery_id} className="flex justify-between border-b border-[#e5e7eb] py-2">
                <span className="font-mono">{d.event_type} · HTTP {d.response_code || '—'} · {d.latency_ms}ms</span>
                <div className="flex items-center gap-2">
                  <StatusChip status={d.status} />
                  {canWrite('keys_webhooks') && (
                    <ActionButton variant="info" onClick={() => replayDelivery(d.delivery_id)}>
                      Replay
                    </ActionButton>
                  )}
                </div>
              </div>
            ))}
            {webhooks.deliveries.length === 0 && <p className="text-[#616161]">No webhook deliveries logged.</p>}
          </div>
        </Panel>
      )}

      <ConfirmActionModal
        open={emergencyOpen}
        onClose={() => setEmergencyOpen(false)}
        title="Global Emergency Revoke All Keys"
        description="Requires Step-Up Re-Authentication and Two-Person Approval. Revokes every active widget key across all tenants."
        expectedPhrase="REVOKE ALL KEYS"
        confirmLabel="Request Global Revoke"
        onConfirm={confirmEmergencyRevoke}
      />
    </div>
  );
};
