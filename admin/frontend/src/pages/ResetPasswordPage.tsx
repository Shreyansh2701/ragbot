import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, Loader2, Lock, ShieldCheck } from 'lucide-react';
import { adminAuthApi } from '../api/client';
import { BrandMark, ErrorBanner } from '../components/Primitives';

type ResetStage = 'loading' | 'invalid' | 'form' | 'success';

export const ResetPasswordPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const token = (searchParams.get('token') || '').trim();

  const [stage, setStage] = useState<ResetStage>('loading');
  const [maskedEmail, setMaskedEmail] = useState('');
  const [mfaEnabled, setMfaEnabled] = useState(true);
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setError('Missing password reset token.');
      setStage('invalid');
      return;
    }
    let active = true;
    adminAuthApi
      .previewResetToken(token)
      .then((res) => {
        if (!active) return;
        setMaskedEmail(res.data.email);
        setMfaEnabled(Boolean(res.data.mfa_enabled));
        setStage('form');
      })
      .catch((err: unknown) => {
        if (!active) return;
        const ax = err as { response?: { data?: { detail?: string } } };
        setError(ax.response?.data?.detail || 'Password reset link is invalid or has expired.');
        setStage('invalid');
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    if (password.length < 12) {
      setError('Password must be at least 12 characters long.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await adminAuthApi.resetPassword(token, password);
      setStage('success');
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not reset password.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-[#eeece7] dark:bg-[#111115] text-[#212121] dark:text-[#f2f2f2] flex flex-col lg:grid lg:grid-cols-12">
      <div className="lg:col-span-6 bg-[#003c33] text-white px-6 py-10 sm:px-12 lg:px-16 lg:py-14 flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <BrandMark className="w-7 h-7" inverted />
            <span className="font-display text-lg font-normal tracking-[-0.02em]">
              GlobalChatbot Super Admin
            </span>
          </div>
          <span className="rounded-[30px] border border-white/25 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.04em] text-[#edfce9]">
            Password Reset
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[44px] font-normal leading-[1.08] tracking-[-0.02em]">
            Choose a strong new staff password.
          </h1>
          <p className="text-base leading-[1.5] text-white/80">
            Staff passwords require at least 12 characters. Resetting your password revokes all active sessions while preserving TOTP MFA.
          </p>
          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 space-y-2 text-xs">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#edfce9]" />
              <span className="font-mono text-white">One-Time Secure Link</span>
            </div>
            <p className="text-white/75 leading-relaxed">
              This link expires automatically and becomes invalid immediately after saving your new password.
            </p>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 font-mono text-[11px] uppercase tracking-[0.03em] text-white/70">
          8h Max / 30m Idle Session
        </div>
      </div>

      <div className="lg:col-span-6 flex items-center justify-center px-4 py-10 sm:px-10">
        <div className="w-full max-w-md rounded-[22px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-8 sm:p-10">
          {stage === 'loading' && (
            <div className="py-12 flex justify-center">
              <Loader2 className="w-6 h-6 animate-spin text-[#003c33]" />
            </div>
          )}

          {stage === 'invalid' && (
            <div className="space-y-4">
              <h2 className="font-display text-[26px] font-normal text-[#17171c] dark:text-white">
                Reset Link Unavailable
              </h2>
              <ErrorBanner message={error} />
              <Link
                to="/forgot-password"
                className="inline-flex w-full justify-center rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors"
              >
                Request a New Reset Link
              </Link>
              <div className="text-center">
                <Link to="/login" className="text-xs text-[#1863dc] hover:underline">
                  Back to Staff Sign In
                </Link>
              </div>
            </div>
          )}

          {stage === 'form' && (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <h2 className="font-display text-[26px] font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Set New Password
                </h2>
                <p className="mt-1.5 text-xs text-[#616161] dark:text-[#93939f]">
                  Resetting password for <span className="font-mono text-[#17171c] dark:text-white">{maskedEmail}</span>.
                  {mfaEnabled ? ' Your existing TOTP MFA stays enabled.' : ''}
                </p>
              </div>
              <ErrorBanner message={error} />
              <div>
                <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
                  New Password (12+ chars)
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#616161] absolute left-3 top-2.5" />
                  <input
                    type="password"
                    minLength={12}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Choose a strong password"
                    className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] pl-9 pr-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
                  />
                </div>
              </div>
              <div>
                <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
                  Confirm Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-[#616161] absolute left-3 top-2.5" />
                  <input
                    type="password"
                    minLength={12}
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter your password"
                    className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] pl-9 pr-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors disabled:opacity-60"
              >
                {busy ? 'Updating...' : 'Update Staff Password'}
              </button>
            </form>
          )}

          {stage === 'success' && (
            <div className="space-y-4">
              <div className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-[#edfce9] text-[#003c33]">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <h2 className="font-display text-[26px] font-normal text-[#17171c] dark:text-white">
                Password Updated
              </h2>
              <p className="text-sm text-[#616161] dark:text-[#93939f] leading-relaxed">
                All previous staff sessions have been revoked. Sign in with your new password and authenticator app.
              </p>
              <Link
                to="/login"
                className="inline-flex w-full justify-center rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors"
              >
                Go to Staff Sign In
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
