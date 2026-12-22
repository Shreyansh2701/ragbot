import React, { useEffect, useState } from 'react';
import { CheckCircle2, Download, ShieldAlert } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ActionButton,
  ConfirmActionModal,
  ErrorBanner,
  LoadingSkeleton,
  PageHeader,
  Panel,
  StatusChip,
  SuccessBanner,
  pillTabClass,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const AuditGovernancePage: React.FC = () => {
  const { staff, canRead } = useAdminAuth();
  const [tab, setTab] = useState<'audit' | 'approvals' | 'break_glass'>('approvals');
  const [auditEvents, setAuditEvents] = useState<any[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<any>(null);
  const [verifyReport, setVerifyReport] = useState<any>(null);
  const [anomalies, setAnomalies] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [policy, setPolicy] = useState<{
    required_approval_persons: number;
    required_peer_approvals: number;
    owner_bypass_approval: boolean;
  }>({
    required_approval_persons: 2,
    required_peer_approvals: 1,
    owner_bypass_approval: true,
  });
  const [bgSessions, setBgSessions] = useState<any[]>([]);
  const [inspectedContent, setInspectedContent] = useState<any>(null);

  const [bgForm, setBgForm] = useState({
    tenant_id: '',
    scope: 'kb:',
    justification: '',
    ticket_ref: '',
    duration_minutes: 60,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmApproval, setConfirmApproval] = useState<{
    approval: any;
    expectedPhrase: string;
    title: string;
    description: string;
  } | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [appRes, bgRes] = await Promise.all([
        adminApi.get('/admin/approvals'),
        adminApi.get('/admin/break-glass').catch(() => ({ data: { items: [] } })),
      ]);
      setApprovals(appRes.data.items);
      if (appRes.data.policy) setPolicy(appRes.data.policy);
      setBgSessions(bgRes.data.items);

      if (canRead('audit_log')) {
        const [aRes, anRes] = await Promise.all([
          adminApi.get('/admin/audit'),
          adminApi.get('/admin/audit/anomalies'),
        ]);
        setAuditEvents(aRes.data.items);
        setAnomalies(anRes.data.items);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load governance views.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const verifyChain = async () => {
    const res = await adminApi.post('/admin/audit/verify');
    setVerifyReport(res.data);
  };

  const exportAudit = async (fmt: 'csv' | 'siem') => {
    const res = await adminApi.get('/admin/audit/export', { params: { fmt }, responseType: 'blob' });
    const url = URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = url;
    a.download = fmt === 'csv' ? 'admin_audit.csv' : 'admin_audit_siem.ndjson';
    a.click();
    URL.revokeObjectURL(url);
  };

  const submitApprovalDecision = async (
    approval: any,
    decision: 'approved' | 'rejected',
    confirmationPhrase?: string,
    note?: string
  ) => {
    const res = await adminApi.post(`/admin/approvals/${approval.approval_id}/decide`, {
      decision,
      note: note || `Decision '${decision}' by ${staff?.email}`,
      confirmation_phrase: confirmationPhrase,
    });
    if (decision === 'approved' && !res.data?.execution && res.data?.approval?.status === 'pending') {
      setNotice(
        `Approval recorded (${res.data.approval.approvals_count}/${res.data.approval.required_approvals} peer approvals). Waiting for remaining approver(s).`
      );
    } else {
      setNotice(`Approval ${decision}.`);
    }
    await load();
  };

  const decideApproval = async (approval: any, decision: 'approved' | 'rejected') => {
    if (decision === 'approved' && approval.action === 'keys.global_emergency_revoke') {
      setConfirmApproval({
        approval,
        expectedPhrase: 'REVOKE ALL KEYS',
        title: 'Confirm Global Emergency Key Revoke',
        description: 'This immediately revokes all active customer widget keys across every tenant.',
      });
      return;
    }
    if (decision === 'approved' && approval.action === 'tenant.permanent_delete') {
      setConfirmApproval({
        approval,
        expectedPhrase: `DELETE ${approval.payload?.slug || approval.resource_id}`,
        title: 'Confirm Permanent Tenant Deletion',
        description: 'This destroys the tenant KMS key (crypto-shredding) and purges all vector collections.',
      });
      return;
    }
    try {
      await submitApprovalDecision(approval, decision);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Approval decision failed.');
    }
  };

  const requestBreakGlass = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await adminApi.post('/admin/break-glass', bgForm);
      setNotice(
        res.data?.approval
          ? `Break-glass session requested (${res.data.session.session_id}). Pending ${policy.required_approval_persons}-person approval.`
          : `Break-glass session activated immediately (${res.data.session.session_id}).`
      );
      setBgForm({ tenant_id: '', scope: 'kb:', justification: '', ticket_ref: '', duration_minutes: 60 });
      await load();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not request break-glass.');
    }
  };

  const inspectContent = async (sessionId: string) => {
    try {
      const res = await adminApi.get(`/admin/break-glass/${sessionId}/inspect`);
      setInspectedContent(res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Content inspection denied.');
    }
  };

  if (loading && approvals.length === 0 && auditEvents.length === 0) return <LoadingSkeleton rows={6} />;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Audit Log, Approvals & Break-Glass"
        subtitle="Immutable SHA-256 hash-chained WORM ledger, two-person approvals, and audited time-boxed tenant content access."
        actions={
          canRead('audit_log') ? (
            <>
              <button
                type="button"
                onClick={verifyChain}
                className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#003c33] text-white px-4 py-1.5 text-xs font-medium"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Verify Hash Chain</span>
              </button>
              <button
                type="button"
                onClick={() => exportAudit('csv')}
                className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] px-3 py-1.5 text-xs"
              >
                <Download className="w-3.5 h-3.5" />
                <span>CSV</span>
              </button>
              <button
                type="button"
                onClick={() => exportAudit('siem')}
                className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#d9d9dd] px-3 py-1.5 text-xs"
              >
                <span>SIEM NDJSON</span>
              </button>
            </>
          ) : null
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      {verifyReport && (
        <div
          className={`rounded-[8px] border p-4 text-xs font-mono ${
            verifyReport.valid
              ? 'border-[#003c33]/30 bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9]'
              : 'border-[#b30000] bg-[#fff5f5] text-[#b30000]'
          }`}
        >
          Chain Status: {verifyReport.valid ? 'VALID (TAMPER-FREE)' : `TAMPER DETECTED AT SEQ ${verifyReport.broken_sequence}`} · Events: {verifyReport.total_events} · WORM File Records: {verifyReport.worm_file_records} · Head: {verifyReport.head_hash.slice(0, 18)}...
        </div>
      )}

      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => setTab('approvals')}
          className={pillTabClass(tab === 'approvals')}
        >
          Two-Person Approvals ({approvals.filter((a) => a.status === 'pending').length})
        </button>
        <button
          type="button"
          onClick={() => setTab('break_glass')}
          className={pillTabClass(tab === 'break_glass')}
        >
          Break-Glass Sessions
        </button>
        {canRead('audit_log') && (
          <button
            type="button"
            onClick={() => setTab('audit')}
            className={pillTabClass(tab === 'audit')}
          >
            Hash-Chained Audit Ledger
          </button>
        )}
      </div>

      {tab === 'approvals' && (
        <Panel
          title={`${
            policy.required_peer_approvals === 0
              ? 'Approval Queue (Direct Execution Configured)'
              : `${policy.required_approval_persons}-Person Approval Queue`
          }${policy.owner_bypass_approval ? ' · Owner Bypass Enabled' : ''}`}
        >
          <div className="space-y-3 text-xs">
            {approvals.map((a) => {
              const alreadyApproved = (a.approved_by_ids || []).includes(staff?.id);
              const ownerCanFinalize = Boolean(policy.owner_bypass_approval && staff?.role_id === 'owner');
              const canDecide = a.status === 'pending' && !alreadyApproved && (a.requested_by !== staff?.id || ownerCanFinalize);
              return (
                <div key={a.approval_id} className="rounded-[8px] border border-[#d9d9dd] dark:border-[#363640] p-3.5 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <code className="font-mono font-medium">{a.action}</code>
                      <StatusChip status={a.status} />
                      {a.status === 'pending' && (a.required_approvals || 1) > 1 && (
                        <span className="rounded-[20px] border border-[#d9d9dd] dark:border-[#363640] px-2 py-0.5 font-mono text-[10px]">
                          {a.approvals_count || 0}/{a.required_approvals} approvals
                        </span>
                      )}
                    </div>
                    <div className="mt-1 text-[#616161] dark:text-[#93939f]">
                      Requested by {a.requested_by_email} · Reason: {a.reason}
                    </div>
                  </div>
                  {canDecide && (
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => decideApproval(a, 'approved')}
                        className="rounded-[32px] bg-[#003c33] text-white px-4 py-1.5 font-medium"
                      >
                        {a.requested_by === staff?.id ? 'Execute (Owner)' : 'Approve'}
                      </button>
                      <button
                        type="button"
                        onClick={() => decideApproval(a, 'rejected')}
                        className="rounded-[30px] border border-[#b30000]/40 text-[#b30000] px-3.5 py-1.5"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                  {a.status === 'pending' && !canDecide && (
                    <span className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
                      {alreadyApproved ? 'Approved by you — awaiting remaining peer' : 'Awaiting peer approval'}
                    </span>
                  )}
                </div>
              );
            })}
            {approvals.length === 0 && <p className="text-[#616161]">No approval requests queued.</p>}
          </div>
        </Panel>
      )}

      {tab === 'break_glass' && (
        <div className="space-y-4">
          <Panel title="Request Break-Glass Content Session">
            <form onSubmit={requestBreakGlass} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
              <input
                type="text"
                required
                placeholder="Tenant UUID"
                value={bgForm.tenant_id}
                onChange={(e) => setBgForm({ ...bgForm, tenant_id: e.target.value })}
                className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono"
              />
              <input
                type="text"
                required
                placeholder="Scope (e.g. kb:<id> or trace:<id>)"
                value={bgForm.scope}
                onChange={(e) => setBgForm({ ...bgForm, scope: e.target.value })}
                className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono"
              />
              <input
                type="text"
                required
                placeholder="Ticket Ref (INC-101)"
                value={bgForm.ticket_ref}
                onChange={(e) => setBgForm({ ...bgForm, ticket_ref: e.target.value })}
                className="rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
              />
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  minLength={8}
                  placeholder="Justification"
                  value={bgForm.justification}
                  onChange={(e) => setBgForm({ ...bgForm, justification: e.target.value })}
                  className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
                />
                <button type="submit" className="rounded-[32px] bg-[#17171c] text-white px-4 py-2 font-medium">
                  Request
                </button>
              </div>
            </form>
          </Panel>

          <Panel title="Break-Glass Sessions">
            <div className="space-y-2 text-xs">
              {bgSessions.map((s) => (
                <div key={s.session_id} className="flex items-center justify-between border-b border-[#e5e7eb] py-2">
                  <div>
                    <span className="font-mono font-medium">{s.scope}</span> · Tenant {s.tenant_id} · {s.ticket_ref}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusChip status={s.status} />
                    {s.status === 'active' && (
                      <ActionButton variant="info" onClick={() => inspectContent(s.session_id)}>
                        Inspect Content
                      </ActionButton>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          {inspectedContent && (
            <Panel title={`Audited Break-Glass Inspection (${inspectedContent.scope})`}>
              <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-4 font-mono text-xs overflow-x-auto">
                {JSON.stringify(inspectedContent, null, 2)}
              </pre>
            </Panel>
          )}
        </div>
      )}

      {tab === 'audit' && canRead('audit_log') && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <Panel title="Immutable Hash-Chained Events" className="lg:col-span-8">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                    <th className="py-2">Seq</th>
                    <th className="py-2">Action</th>
                    <th className="py-2">Actor</th>
                    <th className="py-2">Outcome</th>
                    <th className="py-2">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                  {auditEvents.map((ev) => (
                    <tr
                      key={ev.event_id}
                      onClick={() => setSelectedEvent(ev)}
                      className="cursor-pointer hover:bg-[#eeece7]/60 dark:hover:bg-[#222229]"
                    >
                      <td className="py-2 font-mono">{ev.sequence_number}</td>
                      <td className="py-2 font-mono">{ev.action}</td>
                      <td className="py-2 font-mono">{ev.actor_role || ev.actor_type}</td>
                      <td className="py-2"><StatusChip status={ev.outcome} /></td>
                      <td className="py-2 font-mono">{ev.timestamp.slice(0, 19)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Event Detail & Anomaly Feed" className="lg:col-span-4 space-y-4">
            {selectedEvent ? (
              <pre className="rounded-[8px] bg-[#071829] text-[#edfce9] p-3 font-mono text-[11px] overflow-x-auto">
                {JSON.stringify(selectedEvent, null, 2)}
              </pre>
            ) : (
              <p className="text-xs text-[#616161]">Select any audit row to inspect before/after diffs and SHA-256 chain hashes.</p>
            )}

            <div className="pt-3 border-t border-[#e5e7eb] space-y-2 text-xs">
              <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase text-[#616161]">
                <ShieldAlert className="w-3.5 h-3.5 text-[#ff7759]" />
                <span>Detected Anomalies ({anomalies.length})</span>
              </div>
              {anomalies.map((an, idx) => (
                <div key={idx} className="rounded-[6px] border border-[#ff7759]/40 p-2">
                  <StatusChip status={an.severity} /> <span className="ml-1">{an.detail}</span>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      )}
      {confirmApproval && (
        <ConfirmActionModal
          open={true}
          onClose={() => setConfirmApproval(null)}
          title={confirmApproval.title}
          description={confirmApproval.description}
          expectedPhrase={confirmApproval.expectedPhrase}
          confirmLabel="Approve & Execute"
          onConfirm={async ({ reason, confirmation_phrase }) => {
            await submitApprovalDecision(confirmApproval.approval, 'approved', confirmation_phrase, reason);
          }}
        />
      )}
    </div>
  );
};
