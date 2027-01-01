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
} from '../components/Primitives';
import { DocLimitTarget, SetDocLimitModal } from '../components/SetDocLimitModal';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const KbOpsPage: React.FC = () => {
  const { canWrite } = useAdminAuth();
  const [kbs, setKbs] = useState<any[]>([]);
  const [ops, setOps] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [limitTarget, setLimitTarget] = useState<DocLimitTarget | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [kRes, jRes] = await Promise.all([adminApi.get('/admin/kbs'), adminApi.get('/admin/jobs')]);
      setKbs(kRes.data.items);
      setOps(jRes.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load KB operations.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const triggerReindex = async (kbId: string) => {
    try {
      const res = await adminApi.post(`/admin/kbs/${kbId}/reindex`, {
        reason: 'Operator initiated blue/green re-index',
      });
      setNotice(
        res.data.approval_id
          ? `Re-index cost exceeds threshold — queued for approval (${res.data.approval_id}).`
          : `Blue/green re-index completed (${res.data.index_version}, est $${res.data.estimated_cost_usd}).`
      );
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Re-index failed.');
    }
  };

  const quarantineDoc = async (docId: string) => {
    await adminApi.post(`/admin/documents/${docId}/quarantine`, {
      reason: 'Quarantined via KB Ops desk',
    });
    setNotice('Document quarantined.');
    await load();
  };

  const purgeDoc = async (docId: string) => {
    try {
      const res = await adminApi.post(`/admin/documents/${docId}/purge`, {
        reason: 'Force purge across vector store & cache',
      });
      setNotice(`Purge status: ${res.data.verification_status}`);
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Purge blocked or failed.');
    }
  };

  if (loading && !ops) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="KB & Ingestion Operations"
        subtitle="Cross-tenant knowledge base inventory (metadata-only), failed documents, blue/green re-index, and verified purge queue."
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      <Panel title="Cross-Tenant Knowledge Bases">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                <th className="py-2">KB Name</th>
                <th className="py-2">Tenant</th>
                <th className="py-2">Env</th>
                <th className="py-2">Status</th>
                <th className="py-2 text-right">Docs / Limit</th>
                <th className="py-2 text-right">Chunks</th>
                <th className="py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
              {kbs.map((k) => (
                <tr key={k.kb_id}>
                  <td className="py-2.5 font-medium">{k.name}</td>
                  <td className="py-2.5">{k.tenant_name}</td>
                  <td className="py-2.5"><StatusChip status={k.environment} /></td>
                  <td className="py-2.5"><StatusChip status={k.status} /></td>
                  <td className="py-2.5 text-right font-mono tabular-nums">
                    {k.quota_doc_count ?? k.doc_count} / {k.max_documents ?? 3}
                  </td>
                  <td className="py-2.5 text-right font-mono tabular-nums">{k.chunk_count}</td>
                  <td className="py-2.5 text-right">
                    {canWrite('kb_ops') && (
                      <div className="flex justify-end gap-1.5">
                        <ActionButton
                          variant="neutral"
                          onClick={() =>
                            setLimitTarget({
                              kbId: k.kb_id,
                              name: k.name,
                              tenantName: k.tenant_name,
                              currentLimit: k.max_documents ?? 3,
                              usedDocs: k.quota_doc_count ?? k.doc_count,
                            })
                          }
                        >
                          Set Limit
                        </ActionButton>
                        <ActionButton variant="info" onClick={() => triggerReindex(k.kb_id)}>
                          Re-index (Blue/Green)
                        </ActionButton>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {ops && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Panel title="Failed & Quarantined Documents">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">File</th>
                  <th className="py-2">Stage</th>
                  <th className="py-2">Error Code</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb]">
                {ops.failed_documents.map((d: any) => (
                  <tr key={d.document_id}>
                    <td className="py-2">{d.file_name}</td>
                    <td className="py-2"><StatusChip status={d.stage} /></td>
                    <td className="py-2 font-mono">{d.error_code || '—'}</td>
                    <td className="py-2">
                      {canWrite('kb_ops') && (
                        <div className="flex justify-end gap-1.5">
                          <ActionButton variant="neutral" onClick={() => quarantineDoc(d.document_id)}>
                            Quarantine
                          </ActionButton>
                          <ActionButton variant="danger" onClick={() => purgeDoc(d.document_id)}>
                            Force Purge
                          </ActionButton>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
                {ops.failed_documents.length === 0 && (
                  <tr><td colSpan={4} className="py-4 text-[#616161]">No failed documents across the fleet.</td></tr>
                )}
              </tbody>
            </table>
          </Panel>

          <Panel title="Deletion Verification Queue">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Resource</th>
                  <th className="py-2">Stores</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb]">
                {ops.deletion_verifications.map((v: any) => (
                  <tr key={v.id}>
                    <td className="py-2">{v.resource_label}</td>
                    <td className="py-2 font-mono text-[11px]">
                      Vec:{v.vector_purged ? 'OK' : 'NO'} · Obj:{v.object_store_purged ? 'OK' : 'NO'} · Cache:{v.cache_purged ? 'OK' : 'NO'}
                    </td>
                    <td className="py-2"><StatusChip status={v.status} /></td>
                  </tr>
                ))}
                {ops.deletion_verifications.length === 0 && (
                  <tr><td colSpan={3} className="py-4 text-[#616161]">No pending or historical purge verifications yet.</td></tr>
                )}
              </tbody>
            </table>
          </Panel>
        </div>
      )}

      <SetDocLimitModal
        target={limitTarget}
        onClose={() => setLimitTarget(null)}
        onSaved={async (_kbId, newLimit) => {
          setNotice(`Document upload limit updated to ${newLimit}.`);
          await load();
        }}
      />
    </div>
  );
};
