import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { adminApi } from '../api/client';
import { ErrorBanner, ModalDialog } from './Primitives';

export interface DocLimitTarget {
  kbId: string;
  name: string;
  currentLimit: number;
  usedDocs: number;
  tenantName?: string;
}

export const SetDocLimitModal: React.FC<{
  target: DocLimitTarget | null;
  onClose: () => void;
  onSaved: (kbId: string, newLimit: number) => Promise<void> | void;
}> = ({ target, onClose, onSaved }) => {
  const [limitValue, setLimitValue] = useState('3');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (target) {
      setLimitValue(String(target.currentLimit));
      setReason('');
      setErr(null);
    }
  }, [target]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!target) return;

    const parsed = Number.parseInt(limitValue, 10);
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > 10000) {
      setErr('Enter a whole number between 1 and 10,000.');
      return;
    }
    if (reason.trim().length < 4) {
      setErr('Please enter an audit reason (at least 4 characters).');
      return;
    }

    setSaving(true);
    setErr(null);
    try {
      const res = await adminApi.patch(`/admin/kbs/${target.kbId}/document-limit`, {
        max_documents: parsed,
        reason: reason.trim(),
      });
      await onSaved(target.kbId, res.data?.max_documents ?? parsed);
      onClose();
    } catch (error: unknown) {
      const ax = error as { response?: { data?: { detail?: string } } };
      setErr(ax.response?.data?.detail || 'Failed to update document limit.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      open={target !== null}
      onClose={onClose}
      title="Set Document Upload Limit"
    >
      {target && (
        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div className="rounded-[8px] border border-[#e5e7eb] dark:border-[#2c2c35] bg-[#eeece7]/40 dark:bg-[#17171c] p-3 space-y-1">
            <div className="font-medium text-[#17171c] dark:text-white">{target.name}</div>
            {target.tenantName && (
              <div className="text-[#616161] dark:text-[#93939f]">Tenant: {target.tenantName}</div>
            )}
            <div className="font-mono text-[11px] text-[#616161] dark:text-[#93939f]">
              Current usage: {target.usedDocs} / {target.currentLimit} documents
            </div>
          </div>

          <ErrorBanner message={err} onDismiss={() => setErr(null)} />

          <div>
            <label
              htmlFor="kb-max-documents"
              className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
            >
              Max Documents Per Knowledge Base
            </label>
            <input
              id="kb-max-documents"
              type="number"
              min={1}
              max={10000}
              step={1}
              required
              value={limitValue}
              onChange={(e) => setLimitValue(e.target.value)}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono text-sm focus:border-[#9b60aa] focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-[#616161] dark:text-[#93939f]">
              Default is 3 documents per knowledge base. Sample documents are excluded from this limit.
            </p>
          </div>

          <div>
            <label
              htmlFor="kb-limit-reason"
              className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
            >
              Audit Reason
            </label>
            <textarea
              id="kb-limit-reason"
              rows={2}
              required
              minLength={4}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Ticket ID or reason for changing the upload limit..."
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] px-4 py-2 text-xs font-medium hover:border-[#17171c]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-5 py-2 text-xs font-medium disabled:opacity-60"
            >
              {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>Save Limit</span>
            </button>
          </div>
        </form>
      )}
    </ModalDialog>
  );
};
