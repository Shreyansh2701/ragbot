import React, { useEffect, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { authApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { InvitePreview } from '../types';
import { Lock, Mail, ArrowRight, AlertCircle, ShieldCheck, Key } from 'lucide-react';
import { BrandMark } from '../components/BrandMark';
import { ThemeToggle } from '../components/ThemeToggle';

export const RegisterPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const inviteToken = searchParams.get('invite') || '';
  const [invitePreview, setInvitePreview] = useState<InvitePreview | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const { register, user, loading: authLoading } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    if (!inviteToken) return;
    authApi
      .getInvite(inviteToken)
      .then((res) => {
        setInvitePreview(res.data);
        setEmail(res.data.email);
      })
      .catch((err: unknown) => {
        const axiosErr = err as { response?: { data?: { detail?: string } } };
        setError(axiosErr.response?.data?.detail || 'Invite link is invalid or has expired.');
      });
  }, [inviteToken]);

  if (!authLoading && user) {
    return <Navigate to="/admin" replace />;
  }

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
      await register(email, password, undefined, inviteToken || undefined);
      navigate('/admin');
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(
        axiosErr.response?.data?.detail || 'Registration failed. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-[#eeece7] dark:bg-[#111115] text-[#212121] dark:text-[#f2f2f2] flex flex-col lg:grid lg:grid-cols-12 transition-colors">
      {/* Left Enterprise Green Identity Band */}
      <div className="lg:col-span-6 bg-[#003c33] text-white px-6 py-8 sm:px-10 sm:py-12 lg:px-14 lg:py-14 flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <BrandMark className="w-7 h-7" inverted />
            <span className="font-display text-lg font-normal tracking-[-0.02em] text-white">
              GlobalChatbot
            </span>
          </div>
          <span className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#edfce9] border border-white/20 rounded-[30px] px-3 py-1">
            Operator Workspace
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[48px] font-normal leading-[1.08] tracking-[-0.02em] text-white">
            From company docs to a live embedded assistant.
          </h1>
          <p className="text-base leading-[1.5] text-white/80 max-w-md">
            Create isolated knowledge bases for each product or client, test grounded retrieval, and issue origin-restricted widget keys.
          </p>

          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 space-y-3">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div className="flex items-center gap-2">
                <Key className="w-4 h-4 text-[#ff7759]" />
                <span className="font-mono text-xs text-white">wk_live_scoped_embed</span>
              </div>
              <span className="rounded-[30px] bg-[#edfce9] px-2.5 py-0.5 text-[11px] font-medium text-[#003c33]">
                Chat-Only Scope
              </span>
            </div>
            <div className="flex items-start gap-2.5 text-xs text-white/85 leading-relaxed">
              <ShieldCheck className="w-4 h-4 text-[#edfce9] flex-shrink-0 mt-0.5" />
              <span>
                Every workspace enforces strict tenant ownership and SHA-256 hashed embed keys with optional origin allowlisting.
              </span>
            </div>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-[0.03em] text-white/70">
          <span>CSV · PDF · DOCX · TXT · MD · JSON</span>
          <span>Strict CSP Compatible</span>
        </div>
      </div>

      {/* Right Form Card */}
      <div className="lg:col-span-6 flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8 lg:px-12 bg-[#eeece7] dark:bg-[#111115] relative">
        <div className="w-full max-w-md flex justify-end mb-4">
          <ThemeToggle />
        </div>
        <div className="w-full max-w-md rounded-[22px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] p-8 sm:p-10 transition-colors">
          <div>
            <h2 className="font-display text-[32px] font-normal leading-[1.2] tracking-[-0.01em] text-[#17171c] dark:text-white">
              {invitePreview ? `Join ${invitePreview.workspace_name}` : 'Create an account'}
            </h2>
            <p className="mt-2 text-sm text-[#616161] dark:text-[#93939f]">
              {invitePreview
                ? `You have been invited as a workspace ${invitePreview.role}.`
                : 'Start managing isolated knowledge bases with GlobalChatbot.'}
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
                htmlFor="reg-email"
                className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
              >
                Email Address
              </label>
              <div className="relative">
                <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                  <Mail className="h-4 w-4" />
                </div>
                <input
                  id="reg-email"
                  type="email"
                  required
                  value={email}
                  readOnly={Boolean(invitePreview)}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="block w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] py-2.5 pl-10 pr-3.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] outline-none transition-colors focus:border-[#9b60aa] focus:ring-2 focus:ring-[#4c6ee6]/20 read-only:opacity-70"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="reg-password"
                className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
              >
                Password (min 8 chars)
              </label>
              <div className="relative">
                <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                  <Lock className="h-4 w-4" />
                </div>
                <input
                  id="reg-password"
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
                htmlFor="reg-confirm"
                className="block font-mono text-[12px] uppercase tracking-[0.02em] text-[#212121] dark:text-[#d9d9dd] mb-1.5"
              >
                Confirm Password
              </label>
              <div className="relative">
                <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#75758a] dark:text-[#93939f]">
                  <Lock className="h-4 w-4" />
                </div>
                <input
                  id="reg-confirm"
                  type="password"
                  required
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
                  <span>Create Account</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-6 pt-5 border-t border-[#e5e7eb] dark:border-[#2c2c35] text-center">
            <p className="text-sm text-[#616161] dark:text-[#93939f]">
              Already have an account?{' '}
              <Link
                to="/login"
                className="font-medium text-[#1863dc] dark:text-[#edfce9] underline underline-offset-4 hover:text-[#17171c] dark:hover:text-white transition-colors"
              >
                Sign in
              </Link>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
