import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Lock, ArrowRight, AlertCircle, CheckCircle2, Loader2, ShieldCheck } from 'lucide-react';
import { authApi } from '../api/client';
import { BrandMark } from '../components/BrandMark';
import { ThemeToggle } from '../components/ThemeToggle';

type ResetStage = 'loading' | 'invalid' | 'form' | 'success';

export const ResetPasswordPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const token = (searchParams.get('token') || '').trim();

  const [stage, setStage] = useState<ResetStage>('loading');
  const [maskedEmail, setMaskedEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!token) {
      setError('Missing password reset token.');
      setStage('invalid');
      return;
    }
    let active = true;
    authApi
      .previewResetToken(token)
      .then((res) => {
        if (!active) return;
        setMaskedEmail(res.data.email);
        setStage('form');
      })
      .catch((err: unknown) => {
        if (!active) return;
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Password reset link is invalid or has expired.');
        setStage('invalid');
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    setLoading(true);
    try {
      await authApi.resetPassword(token, password);
      setStage('success');
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Could not reset password. Please request a new link.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-[#eeece7] dark:bg-[#111115] text-[#212121] dark:text-[#f2f2f2] flex flex-col lg:grid lg:grid-cols-12 transition-colors">
      <div className="lg:col-span-6 bg-[#003c33] text-white px-6 py-8 sm:px-10 sm:py-12 lg:px-14 lg:py-14 flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <BrandMark className="w-7 h-7" inverted />
            <span className="font-display text-lg font-normal tracking-[-0.02em] text-white">
              GlobalChatbot
            </span>
          </div>
          <span className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#edfce9] border border-white/20 rounded-[30px] px-3 py-1">
            Password Reset
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[46px] font-normal leading-[1.08] tracking-[-0.02em] text-white">
            Set a strong new password.
          </h1>
          <p className="text-base leading-[1.5] text-white/80 max-w-md">
            Once saved, this reset link expires immediately and all existing browser sessions are revoked.
          </p>
          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 flex items-start gap-3 text-xs text-white/85 leading-relaxed">
            <ShieldCheck className="w-4 h-4 text-[#edfce9] flex-shrink-0 mt-0.5" />
            <span>
              Passwords are stored using Argon2id hashing and never logged or transmitted in plaintext.
            </span>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-[0.03em] text-white/70">
          <span>Argon2id Protected</span>
          <span>Single-Use Link</span>
        </div>
      </div>

      <div className="lg:col-span-6 flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8 lg:px-12 bg-[#eeece7] dark:bg-[#111115]">
        <div className="w-full max-w-md flex justify-end mb-4">
          <ThemeToggle />
        </div>
        <div className="w-full max-w-md rounded-[22px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] p-8 sm:p-10 transition-colors">
          {stage === 'loading' && (
            <div className="py-12 flex justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-[#003c33] dark:text-[#edfce9]" />
            </div>
          )}

          {stage === 'invalid' && (
            <div className="space-y-5">
              <h2 className="font-display text-[28px] font-normal text-[#17171c] dark:text-white">
                Link unavailable
              </h2>
              {error && (
                <div
                  role="alert"
                  className="flex items-start gap-2.5 rounded-[8px] border border-[#b30000] dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#b30000]/15 p-3.5 text-xs text-[#b30000] dark:text-[#ffad9b]"
                >
                  <AlertCircle className="h-4 w-4 flex-shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}
              <Link
                to="/forgot-password"
                className="flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] dark:bg-white py-3 px-6 text-sm font-medium text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9]"
              >
                <span>Request a new reset link</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
              <div className="text-center">
                <Link
                  to="/login"
                  className="text-sm font-medium text-[#1863dc] dark:text-[#edfce9] underline underline-offset-4"
                >
                  Back to Sign in
                </Link>
              </div>
            </div>
          )}

          {stage === 'form' && (
            <>
              <div>
                <h2 className="font-display text-[32px] font-normal leading-[1.2] tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Choose new password
                </h2>
                <p className="mt-2 text-sm text-[#616161] dark:text-[#93939f]">
                  Resetting password for <span className="font-mono text-[#17171c] dark:text-white">{maskedEmail}</span>.
                </p>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mt-6 flex items-start gap-2.5 rounded-[8px] border border-[#b30000] dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#b30000]/15 p-3.5 text-xs text-[#b30000] dark:text-[#ffad9b]"
                >
                  <AlertCircle className="h-4 w-4 flex-shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              <form className="mt-7 space-y-4" onSubmit={handleSubmit}>
                <div>
                  <label
                    htmlFor="reset-password"
                    className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
                  >
                    New Password (min 8 chars)
                  </label>
                  <div className="relative">
                    <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                      <Lock className="h-4 w-4" />
                    </div>
                    <input
                      id="reset-password"
                      type="password"
                      required
                      minLength={8}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="block w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] py-2.5 pl-10 pr-3.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] outline-none transition-colors focus:border-[#9b60aa] focus:ring-2 focus:ring-[#4c6ee6]/20"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="reset-confirm"
                    className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
                  >
                    Confirm New Password
                  </label>
                  <div className="relative">
                    <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                      <Lock className="h-4 w-4" />
                    </div>
                    <input
                      id="reset-confirm"
                      type="password"
                      required
                      minLength={8}
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="••••••••"
                      className="block w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] py-2.5 pl-10 pr-3.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] outline-none transition-colors focus:border-[#9b60aa] focus:ring-2 focus:ring-[#4c6ee6]/20"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="mt-2 flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] dark:bg-white py-3 px-6 text-sm font-medium text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-50"
                >
                  {loading ? (
                    <div className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
                  ) : (
                    <>
                      <span>Update password</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
              </form>
            </>
          )}

          {stage === 'success' && (
            <div className="space-y-5">
              <div className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-[#edfce9] text-[#003c33]">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <div>
                <h2 className="font-display text-[28px] font-normal leading-[1.2] tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Password updated
                </h2>
                <p className="mt-2 text-sm text-[#616161] dark:text-[#93939f]">
                  Your password has been changed and previous sessions were signed out.
                </p>
              </div>
              <Link
                to="/login"
                className="flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] dark:bg-white py-3 px-6 text-sm font-medium text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9]"
              >
                <span>Sign in with new password</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
