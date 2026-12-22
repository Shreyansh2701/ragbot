import React, { useEffect, useState } from 'react';
import { Check, Copy, LogOut, Mail, Pencil, ShieldOff, Unlock } from 'lucide-react';
import { adminApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import {
  ActionButton,
  ErrorBanner,
  LoadingSkeleton,
  ModalDialog,
  PageHeader,
  Panel,
  StatTile,
  StatusChip,
  SuccessBanner,
  pillTabClass,
} from '../components/Primitives';

/* eslint-disable @typescript-eslint/no-explicit-any */
export const UsersStaffPage: React.FC = () => {
  const { canWrite, staff: me } = useAdminAuth();
  const [tab, setTab] = useState<'users' | 'staff'>('users');
  const [users, setUsers] = useState<any[]>([]);
  const [staffRows, setStaffRows] = useState<any[]>([]);
  const [staffKpis, setStaffKpis] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [createStaffOpen, setCreateStaffOpen] = useState(false);
  const [newStaff, setNewStaff] = useState({
    email: '',
    name: '',
    role_id: 'support',
    reason: '',
  });
  const [inviteFallback, setInviteFallback] = useState<{
    email: string;
    inviteUrl: string;
    error: string | null;
  } | null>(null);
  const [copiedInvite, setCopiedInvite] = useState(false);
  const [editRoleTarget, setEditRoleTarget] = useState<{
    staff_id: string;
    name: string;
    email: string;
    role_id: string;
  } | null>(null);
  const [editRoleForm, setEditRoleForm] = useState({ role_id: 'support', reason: '' });
  const [editRoleError, setEditRoleError] = useState<string | null>(null);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [uRes, sRes] = await Promise.allSettled([
        adminApi.get('/admin/users'),
        adminApi.get('/admin/staff'),
      ]);
      if (uRes.status === 'fulfilled') setUsers(uRes.value.data.items);
      if (sRes.status === 'fulfilled') {
        setStaffRows(sRes.value.data.items);
        setStaffKpis(sRes.value.data.kpis);
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Failed to load directory.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const userAction = async (userId: string, action: 'unlock' | 'force-logout' | 'resend-invite' | 'disable' | 'reset-mfa') => {
    const key = `${userId}:${action}`;
    setBusyKey(key);
    try {
      const res = await adminApi.post(`/admin/users/${userId}/${action}`, {
        reason: `Support operator executed ${action}`,
      });
      setNotice(
        res.data?.approval_id
          ? `MFA reset submitted for two-person approval (${res.data.approval_id}).`
          : `Action '${action}' completed.`
      );
      await loadAll();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Action denied or failed.');
    } finally {
      setBusyKey(null);
    }
  };

  const handleInviteResult = (email: string, data: any) => {
    if (data?.email_sent) {
      setNotice(`Invitation email sent to ${email}.`);
    } else {
      setInviteFallback({
        email,
        inviteUrl: data?.invite_url || '',
        error: data?.email_error || 'SMTP email could not be sent.',
      });
    }
  };

  const handleCreateStaff = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetEmail = newStaff.email;
    setBusyKey('create_staff');
    setError(null);
    try {
      const res = await adminApi.post('/admin/staff', newStaff);
      setCreateStaffOpen(false);
      setNewStaff({ email: '', name: '', role_id: 'support', reason: '' });
      handleInviteResult(targetEmail, res.data);
      await loadAll();
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not invite staff member.');
    } finally {
      setBusyKey(null);
    }
  };

  const resendStaffInvite = async (staffRow: any) => {
    const key = `staff:${staffRow.staff_id}:resend`;
    setBusyKey(key);
    setError(null);
    try {
      const res = await adminApi.post(`/admin/staff/${staffRow.staff_id}/resend-invite`, {
        reason: 'Owner resent staff invitation / password setup email',
      });
      handleInviteResult(staffRow.email, res.data);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not resend staff invite.');
    } finally {
      setBusyKey(null);
    }
  };

  const copyInviteUrl = async () => {
    if (!inviteFallback?.inviteUrl) return;
    try {
      await navigator.clipboard.writeText(inviteFallback.inviteUrl);
      setCopiedInvite(true);
      window.setTimeout(() => setCopiedInvite(false), 2000);
    } catch {
      // Clipboard API unavailable
    }
  };

  const offboardStaff = async (staffId: string) => {
    await adminApi.patch(`/admin/staff/${staffId}`, {
      status: 'offboarded',
      reason: 'Staff offboarding initiated — revoking all sessions',
    });
    setNotice('Staff member offboarded and active sessions revoked.');
    await loadAll();
  };

  const openEditRoleModal = (staffRow: any) => {
    setEditRoleTarget({
      staff_id: staffRow.staff_id,
      name: staffRow.name,
      email: staffRow.email,
      role_id: staffRow.role_id,
    });
    setEditRoleForm({ role_id: staffRow.role_id, reason: '' });
    setEditRoleError(null);
  };

  const handleSaveRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editRoleTarget) return;
    setBusyKey(`staff:${editRoleTarget.staff_id}:role`);
    setEditRoleError(null);
    setError(null);
    try {
      const res = await adminApi.patch(`/admin/staff/${editRoleTarget.staff_id}`, {
        role_id: editRoleForm.role_id,
        reason: editRoleForm.reason.trim(),
      });
      const targetEmail = editRoleTarget.email;
      setEditRoleTarget(null);
      setNotice(
        res.data?.approval_id
          ? `Role change for ${targetEmail} submitted for peer approval (${res.data.approval_id}).`
          : `Role updated to '${editRoleForm.role_id}' for ${targetEmail}.`
      );
      await loadAll();
    } catch (err: unknown) {
      const ax = err as { response?: { status?: number; data?: { detail?: string } } };
      setEditRoleError(ax.response?.data?.detail || 'Could not update staff role.');
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="Users & Staff Management"
        subtitle="Cross-tenant user metadata directory and isolated platform staff accounts."
        actions={
          canWrite('users_staff') && tab === 'staff' ? (
            <button
              type="button"
              onClick={() => setCreateStaffOpen(true)}
              className="rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-4 py-1.5 text-xs font-medium"
            >
              Invite Staff Account
            </button>
          ) : null
        }
      />

      <ErrorBanner message={error} onDismiss={() => setError(null)} />
      <SuccessBanner message={notice} onDismiss={() => setNotice(null)} />

      <div className="flex gap-2">
        {[
          { id: 'users', label: 'Tenant Users (Metadata)' },
          { id: 'staff', label: 'Platform Staff' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={pillTabClass(tab === t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : tab === 'users' ? (
        <Panel title="Cross-Tenant User Directory">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Email</th>
                  <th className="py-2">Tenant</th>
                  <th className="py-2">Role</th>
                  <th className="py-2">Status</th>
                  <th className="py-2 text-right">Support-Safe Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5">{u.email}</td>
                    <td className="py-2.5">{u.tenant_name}</td>
                    <td className="py-2.5 font-mono">{u.tenant_role}</td>
                    <td className="py-2.5"><StatusChip status={u.status} /></td>
                    <td className="py-2.5">
                      {canWrite('users_staff') && (
                        <div className="flex flex-wrap justify-end gap-1.5">
                          <ActionButton
                            variant="neutral"
                            icon={<Unlock className="w-3 h-3" aria-hidden="true" />}
                            loading={busyKey === `${u.id}:unlock`}
                            disabled={busyKey !== null}
                            onClick={() => userAction(u.id, 'unlock')}
                          >
                            Unlock
                          </ActionButton>
                          <ActionButton
                            variant="info"
                            icon={<Mail className="w-3 h-3" aria-hidden="true" />}
                            loading={busyKey === `${u.id}:resend-invite`}
                            disabled={busyKey !== null}
                            onClick={() => userAction(u.id, 'resend-invite')}
                          >
                            Resend Invite
                          </ActionButton>
                          <ActionButton
                            variant="neutral"
                            icon={<LogOut className="w-3 h-3" aria-hidden="true" />}
                            loading={busyKey === `${u.id}:force-logout`}
                            disabled={busyKey !== null}
                            onClick={() => userAction(u.id, 'force-logout')}
                          >
                            Force Logout
                          </ActionButton>
                          <ActionButton
                            variant="danger"
                            icon={<ShieldOff className="w-3 h-3" aria-hidden="true" />}
                            loading={busyKey === `${u.id}:reset-mfa`}
                            disabled={busyKey !== null}
                            onClick={() => userAction(u.id, 'reset-mfa')}
                          >
                            Reset MFA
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
      ) : tab === 'staff' ? (
        <div className="space-y-4">
          {staffKpis && (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <StatTile label="Total Staff" value={staffKpis.total_staff} />
              <StatTile label="MFA Coverage" value={`${staffKpis.mfa_coverage_pct}%`} tone="good" />
              <StatTile label="Privileged Accounts" value={staffKpis.privileged_count} />
              <StatTile label="Stale (90d+)" value={staffKpis.stale_accounts} />
            </div>
          )}
          <Panel title="Staff Accounts (Isolated Identity Store)">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[#d9d9dd] font-mono text-[10px] uppercase text-[#616161]">
                  <th className="py-2">Name / Email</th>
                  <th className="py-2">Role</th>
                  <th className="py-2">MFA</th>
                  <th className="py-2">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35]">
                {staffRows.map((s) => (
                  <tr key={s.staff_id}>
                    <td className="py-2.5">
                      <div className="font-medium">{s.name}</div>
                      <div className="font-mono text-[11px] text-[#616161]">{s.email}</div>
                    </td>
                    <td className="py-2.5 font-mono">{s.role_id}</td>
                    <td className="py-2.5"><StatusChip status={s.mfa_enabled ? 'verified' : 'pending'} /></td>
                    <td className="py-2.5"><StatusChip status={s.status} /></td>
                    <td className="py-2.5 text-right">
                      {canWrite('users_staff') && s.staff_id !== me?.id && s.status === 'active' && (
                        <div className="flex flex-wrap justify-end gap-1.5">
                          {me?.role_id === 'owner' && (
                            <ActionButton
                              variant="neutral"
                              icon={<Pencil className="w-3 h-3" aria-hidden="true" />}
                              loading={busyKey === `staff:${s.staff_id}:role`}
                              disabled={busyKey !== null}
                              onClick={() => openEditRoleModal(s)}
                            >
                              Edit Role
                            </ActionButton>
                          )}
                          <ActionButton
                            variant="info"
                            icon={<Mail className="w-3 h-3" aria-hidden="true" />}
                            loading={busyKey === `staff:${s.staff_id}:resend`}
                            disabled={busyKey !== null}
                            onClick={() => resendStaffInvite(s)}
                          >
                            Resend Invite
                          </ActionButton>
                          <ActionButton variant="danger" onClick={() => offboardStaff(s.staff_id)}>
                            Offboard
                          </ActionButton>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      ) : null}

      <ModalDialog open={createStaffOpen} onClose={() => setCreateStaffOpen(false)} title="Invite Staff Account">
        <form onSubmit={handleCreateStaff} className="space-y-3 text-xs">
          <p className="text-[#616161] dark:text-[#93939f] leading-relaxed">
            An invitation email with a one-time setup link will be sent so the new member can choose their own password and enroll mandatory MFA.
          </p>
          <input
            type="text"
            required
            placeholder="Full name"
            value={newStaff.name}
            onChange={(e) => setNewStaff({ ...newStaff, name: e.target.value })}
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
          />
          <input
            type="email"
            required
            placeholder="staff@company.com"
            value={newStaff.email}
            onChange={(e) => setNewStaff({ ...newStaff, email: e.target.value })}
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
          />
          <select
            value={newStaff.role_id}
            onChange={(e) => setNewStaff({ ...newStaff, role_id: e.target.value })}
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
          >
            <option value="ops">Platform Ops</option>
            <option value="support">Support</option>
            <option value="finance">Billing / Finance</option>
            <option value="security">Security & Compliance</option>
            <option value="cs">Customer Success</option>
            <option value="analyst">Analyst (Read-Only)</option>
            <option value="owner">Owner / Super Admin</option>
          </select>
          <input
            type="text"
            required
            minLength={4}
            placeholder="Provisioning reason / ticket"
            value={newStaff.reason}
            onChange={(e) => setNewStaff({ ...newStaff, reason: e.target.value })}
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
          />
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCreateStaffOpen(false)} className="rounded-[30px] border border-[#d9d9dd] px-4 py-2">Cancel</button>
            <button type="submit" disabled={busyKey === 'create_staff'} className="rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-5 py-2 disabled:opacity-60">
              {busyKey === 'create_staff' ? 'Sending Invite...' : 'Send Invite'}
            </button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(editRoleTarget)}
        onClose={() => {
          setEditRoleTarget(null);
          setEditRoleError(null);
        }}
        title="Edit Staff Role"
      >
        {editRoleTarget && (
          <form onSubmit={handleSaveRole} className="space-y-3 text-xs">
            <p className="text-[#616161] dark:text-[#93939f]">
              Update role for <span className="font-medium text-[#17171c] dark:text-white">{editRoleTarget.name}</span>{' '}
              (<span className="font-mono">{editRoleTarget.email}</span>).
            </p>
            <ErrorBanner message={editRoleError} onDismiss={() => setEditRoleError(null)} />
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.03em] text-[#616161] mb-1">
                Role
              </label>
              <select
                aria-label="Staff role"
                value={editRoleForm.role_id}
                onChange={(e) => setEditRoleForm({ ...editRoleForm, role_id: e.target.value })}
                className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-2.5 py-2"
              >
                <option value="ops">Platform Ops</option>
                <option value="support">Support</option>
                <option value="finance">Billing / Finance</option>
                <option value="security">Security & Compliance</option>
                <option value="cs">Customer Success</option>
                <option value="analyst">Analyst (Read-Only)</option>
                <option value="owner">Owner / Super Admin</option>
              </select>
            </div>
            <div>
              <label className="block font-mono text-[10px] uppercase tracking-[0.03em] text-[#616161] mb-1">
                Audit Reason
              </label>
              <input
                type="text"
                required
                minLength={4}
                placeholder="Reason for role change"
                value={editRoleForm.reason}
                onChange={(e) => setEditRoleForm({ ...editRoleForm, reason: e.target.value })}
                className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  setEditRoleTarget(null);
                  setEditRoleError(null);
                }}
                className="rounded-[30px] border border-[#d9d9dd] px-4 py-2"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busyKey === `staff:${editRoleTarget.staff_id}:role` || editRoleForm.role_id === editRoleTarget.role_id}
                className="rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-5 py-2 disabled:opacity-50"
              >
                Save Role
              </button>
            </div>
          </form>
        )}
      </ModalDialog>

      <ModalDialog
        open={Boolean(inviteFallback)}
        onClose={() => {
          setInviteFallback(null);
          setCopiedInvite(false);
        }}
        title="Invite Created (Email Not Sent)"
      >
        {inviteFallback && (
          <div className="space-y-3 text-xs">
            <div className="rounded-[8px] border border-[#fb923c]/50 bg-[#fff7ed] dark:bg-[#ff7759]/15 p-3 text-[#9a3412] dark:text-[#ffad9b]">
              Could not deliver email to <span className="font-mono">{inviteFallback.email}</span>: {inviteFallback.error}
            </div>
            <p className="text-[#616161] dark:text-[#93939f]">
              Share this one-time setup link manually, or configure <span className="font-mono">SMTP_*</span> variables in <span className="font-mono">admin/.env</span> to send emails automatically:
            </p>
            <div className="flex items-center gap-2">
              <input
                type="text"
                readOnly
                value={inviteFallback.inviteUrl}
                className="flex-1 rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-[#eeece7]/50 dark:bg-[#17171c] px-3 py-2 font-mono text-[11px]"
              />
              <button
                type="button"
                onClick={copyInviteUrl}
                className="inline-flex items-center gap-1 rounded-[30px] bg-[#003c33] text-white px-3.5 py-2 font-medium"
              >
                {copiedInvite ? <><Check className="w-3.5 h-3.5" /> Copied</> : <><Copy className="w-3.5 h-3.5" /> Copy</>}
              </button>
            </div>
            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={() => {
                  setInviteFallback(null);
                  setCopiedInvite(false);
                }}
                className="rounded-[30px] border border-[#d9d9dd] px-4 py-1.5"
              >
                Done
              </button>
            </div>
          </div>
        )}
      </ModalDialog>
    </div>
  );
};
