import React, { useState } from 'react';
import { KeyRound, Loader2 } from 'lucide-react';
import { adminAuthApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import { ErrorBanner, ModalDialog } from './Primitives';

export const StepUpModal: React.FC = () => {
  const { stepUpOpen, setStepUpOpen, refreshProfile } = useAdminAuth();
  const [password, setPassword] = useState('');
  const [totp, setTotp] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await adminAuthApi.stepUp(password, totp);
      await refreshProfile();
      setPassword('');
      setTotp('');
      setStepUpOpen(false);
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Step-up verification failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalDialog
      open={stepUpOpen}
      onClose={() => setStepUpOpen(false)}
      title="Step-Up Re-Authentication"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <p className="text-xs text-[#616161] dark:text-[#93939f]">
          Destructive, financial, and approval actions require fresh staff password + TOTP verification (valid for 5 minutes).
        </p>

        <ErrorBanner message={error} />

        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
            Staff Password
          </label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
          />
        </div>

        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
            6-Digit Authenticator Code
          </label>
          <input
            type="text"
            inputMode="numeric"
            maxLength={6}
            value={totp}
            onChange={(e) => setTotp(e.target.value.replace(/\D/g, ''))}
            placeholder="000000"
            required
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono text-sm tracking-[0.2em] focus:border-[#9b60aa] focus:outline-none"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setStepUpOpen(false)}
            className="rounded-[30px] border border-[#d9d9dd] dark:border-[#363640] px-4 py-2 text-xs font-medium"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white px-5 py-2 text-xs font-medium disabled:opacity-60"
          >
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <KeyRound className="w-3.5 h-3.5" />}
            <span>Verify Step-Up</span>
          </button>
        </div>
      </form>
    </ModalDialog>
  );
};
