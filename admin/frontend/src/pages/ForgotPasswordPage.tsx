import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Mail, ShieldCheck } from 'lucide-react';
import { adminAuthApi } from '../api/client';
import { BrandMark, ErrorBanner } from '../components/Primitives';

export const ForgotPasswordPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sentMessage, setSentMessage] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await adminAuthApi.forgotPassword(email.trim());
      setSentMessage(
        res.data.message ||
          'If an active staff account exists for that email address, a password reset link has been sent.'
      );
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not process your request. Please try again.');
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
            Staff Recovery
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[44px] font-normal leading-[1.08] tracking-[-0.02em]">
            Reset your staff console password.
          </h1>
          <p className="text-base leading-[1.5] text-white/80">
            Enter your staff email to receive a one-time reset link. Mandatory TOTP MFA remains enabled after resetting your password.
          </p>
          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 space-y-2 text-xs">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#edfce9]" />
              <span className="font-mono text-white">MFA Preserved</span>
            </div>
            <p className="text-white/75 leading-relaxed">
              Password resets revoke all active staff sessions immediately and are recorded in the hash-chained audit log.
            </p>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 font-mono text-[11px] uppercase tracking-[0.03em] text-white/70">
          SHA-256 Token Hash · IP Allowlist Protected
        </div>
      </div>

      <div className="lg:col-span-6 flex items-center justify-center px-4 py-10 sm:px-10">
        <div className="w-full max-w-md rounded-[22px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-8 sm:p-10">
          {sentMessage ? (
            <div className="space-y-4">
              <div className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-[#edfce9] text-[#003c33]">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <h2 className="font-display text-[26px] font-normal text-[#17171c] dark:text-white">
                Check your inbox
              </h2>
              <p className="text-sm text-[#616161] dark:text-[#93939f] leading-relaxed">
                {sentMessage}
              </p>
              <Link
                to="/login"
                className="inline-flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors"
              >
                <ArrowLeft className="w-4 h-4" />
                Back to Staff Sign In
              </Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <h2 className="font-display text-[28px] font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Forgot Password
                </h2>
                <p className="mt-1.5 text-sm text-[#616161] dark:text-[#93939f]">
                  Enter your platform staff email address to receive a one-time reset link.
                </p>
              </div>
              <ErrorBanner message={error} />
              <div>
                <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
                  Staff Email
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[#616161] absolute left-3 top-2.5" />
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="staff@company.com"
                    required
                    className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] pl-9 pr-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors disabled:opacity-60"
              >
                {busy ? 'Sending...' : 'Send Reset Link'}
              </button>
              <div className="pt-2 text-center">
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1863dc] dark:text-[#edfce9] hover:underline"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  Back to Staff Sign In
                </Link>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
