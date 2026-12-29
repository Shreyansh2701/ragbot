import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Mail, ArrowLeft, ArrowRight, AlertCircle, CheckCircle2, ShieldCheck } from 'lucide-react';
import { authApi } from '../api/client';
import { BrandMark } from '../components/BrandMark';
import { ThemeToggle } from '../components/ThemeToggle';

export const ForgotPasswordPage: React.FC = () => {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sentMessage, setSentMessage] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await authApi.forgotPassword(email.trim());
      setSentMessage(
        res.data.message ||
          'If an active account exists for that email address, a password reset link has been sent.'
      );
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(
        axiosErr.response?.data?.detail || 'Could not process your request right now. Please try again.'
      );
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
            Account Recovery
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[46px] font-normal leading-[1.08] tracking-[-0.02em] text-white">
            Regain secure access to your workspace.
          </h1>
          <p className="text-base leading-[1.5] text-white/80 max-w-md">
            We will send a single-use reset link to your email address. Resetting your password automatically signs out all active sessions.
          </p>
          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 flex items-start gap-3 text-xs text-white/85 leading-relaxed">
            <ShieldCheck className="w-4 h-4 text-[#edfce9] flex-shrink-0 mt-0.5" />
            <span>
              Reset links are SHA-256 hashed in our database, expire automatically, and can only be used once.
            </span>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-[0.03em] text-white/70">
          <span>One-Time Token</span>
          <span>Session Revocation on Reset</span>
        </div>
      </div>

      <div className="lg:col-span-6 flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8 lg:px-12 bg-[#eeece7] dark:bg-[#111115]">
        <div className="w-full max-w-md flex justify-end mb-4">
          <ThemeToggle />
        </div>
        <div className="w-full max-w-md rounded-[22px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] p-8 sm:p-10 transition-colors">
          {sentMessage ? (
            <div className="space-y-5">
              <div className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-[#edfce9] text-[#003c33]">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <div>
                <h2 className="font-display text-[28px] font-normal leading-[1.2] tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Check your inbox
                </h2>
                <p className="mt-2 text-sm text-[#616161] dark:text-[#93939f] leading-relaxed">
                  {sentMessage}
                </p>
              </div>
              <Link
                to="/login"
                className="flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] dark:bg-white py-3 px-6 text-sm font-medium text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9]"
              >
                <ArrowLeft className="h-4 w-4" />
                <span>Back to Sign in</span>
              </Link>
            </div>
          ) : (
            <>
              <div>
                <h2 className="font-display text-[32px] font-normal leading-[1.2] tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Forgot password
                </h2>
                <p className="mt-2 text-sm text-[#616161] dark:text-[#93939f]">
                  Enter the email address associated with your account and we&apos;ll send you a reset link.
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

              <form className="mt-7 space-y-5" onSubmit={handleSubmit}>
                <div>
                  <label
                    htmlFor="forgot-email"
                    className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
                  >
                    Email Address
                  </label>
                  <div className="relative">
                    <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                      <Mail className="h-4 w-4" />
                    </div>
                    <input
                      id="forgot-email"
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="name@company.com"
                      className="block w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] py-2.5 pl-10 pr-3.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] outline-none transition-colors focus:border-[#9b60aa] focus:ring-2 focus:ring-[#4c6ee6]/20"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="flex w-full items-center justify-center gap-2 rounded-[32px] bg-[#17171c] dark:bg-white py-3 px-6 text-sm font-medium text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-50"
                >
                  {loading ? (
                    <div className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
                  ) : (
                    <>
                      <span>Send reset link</span>
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
              </form>

              <div className="mt-6 pt-5 border-t border-[#e5e7eb] dark:border-[#2c2c35] text-center">
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1.5 text-sm font-medium text-[#1863dc] dark:text-[#edfce9] underline underline-offset-4 hover:text-[#17171c] dark:hover:text-white transition-colors"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>Back to Sign in</span>
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
