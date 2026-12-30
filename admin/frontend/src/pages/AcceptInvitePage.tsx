import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Check, Copy, KeyRound, Loader2, Lock, ShieldCheck } from 'lucide-react';
import { adminAuthApi } from '../api/client';
import { useAdminAuth } from '../context/AdminAuthContext';
import { BrandMark, ErrorBanner } from '../components/Primitives';
import { QrCode } from '../components/QrCode';

type InviteStage = 'loading' | 'invalid' | 'set_password' | 'mfa_enroll' | 'mfa_verify' | 'recovery_codes';

export const AcceptInvitePage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const token = (searchParams.get('token') || '').trim();
  const { completeAuthSession } = useAdminAuth();
  const navigate = useNavigate();

  const [stage, setStage] = useState<InviteStage>('loading');
  const [inviteMeta, setInviteMeta] = useState<{
    email: string;
    name: string;
    role_id: string;
    mfa_enabled: boolean;
    expires_at: string;
  } | null>(null);

  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [recoveryInput, setRecoveryInput] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);

  const [challengeToken, setChallengeToken] = useState('');
  const [totpSecret, setTotpSecret] = useState('');
  const [totpUri, setTotpUri] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [pendingAccessToken, setPendingAccessToken] = useState('');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedSecret, setCopiedSecret] = useState(false);

  useEffect(() => {
    if (!token) {
      setError('Missing invitation token.');
      setStage('invalid');
      return;
    }
    let active = true;
    adminAuthApi
      .previewInvite(token)
      .then((res) => {
        if (!active) return;
        setInviteMeta(res.data);
        setStage('set_password');
      })
      .catch((err: unknown) => {
        if (!active) return;
        const ax = err as { response?: { data?: { detail?: string } } };
        setError(ax.response?.data?.detail || 'Invite link is invalid or has expired.');
        setStage('invalid');
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await adminAuthApi.acceptInvite(token, password);
      setChallengeToken(res.data.challenge_token);
      if (res.data.mfa_setup_required) {
        setTotpSecret(res.data.totp_secret);
        setTotpUri(res.data.totp_uri);
        setStage('mfa_enroll');
      } else {
        setStage('mfa_verify');
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Could not accept invitation.');
    } finally {
      setBusy(false);
    }
  };

  const handleEnrollConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await adminAuthApi.enrollMfa(challengeToken, totpCode);
      if (res.data.recovery_codes?.length) {
        setRecoveryCodes(res.data.recovery_codes);
        setPendingAccessToken(res.data.access_token);
        setStage('recovery_codes');
      } else {
        await completeAuthSession(res.data.access_token);
        navigate('/overview');
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'Invalid TOTP verification code.');
    } finally {
      setBusy(false);
    }
  };

  const handleMfaVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await adminAuthApi.verifyMfa(
        challengeToken,
        useRecovery ? { recovery_code: recoveryInput } : { totp_code: totpCode }
      );
      await completeAuthSession(res.data.access_token);
      navigate('/overview');
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { detail?: string } } };
      setError(ax.response?.data?.detail || 'MFA verification failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleCopySecret = async () => {
    if (!totpSecret) return;
    try {
      await navigator.clipboard.writeText(totpSecret);
      setCopiedSecret(true);
      window.setTimeout(() => setCopiedSecret(false), 2000);
    } catch {
      // Clipboard API unavailable
    }
  };

  const finishRecoveryReveal = async () => {
    await completeAuthSession(pendingAccessToken);
    navigate('/overview');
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
            Staff Invitation
          </span>
        </div>

        <div className="my-10 lg:my-auto max-w-lg space-y-6">
          <h1 className="font-display text-3xl sm:text-4xl xl:text-[44px] font-normal leading-[1.08] tracking-[-0.02em]">
            Activate your platform staff account.
          </h1>
          <p className="text-base leading-[1.5] text-white/80">
            Choose a strong password of your own and enroll mandatory TOTP MFA to access the Super Admin console.
          </p>
          <div className="rounded-[8px] bg-[#17171c] border border-white/15 p-5 space-y-2 text-xs">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#edfce9]" />
              <span className="font-mono text-white">One-Time Secure Link</span>
            </div>
            <p className="text-white/75 leading-relaxed">
              This link expires automatically and becomes unusable immediately after your password is saved.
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
                Invite Unavailable
              </h2>
              <ErrorBanner message={error} />
              <p className="text-xs text-[#616161] dark:text-[#93939f]">
                Ask a Platform Owner to click <strong>Resend Invite</strong> on the Users &amp; Staff page to generate a fresh link.
              </p>
              <Link
                to="/login"
                className="inline-flex w-full justify-center rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium transition-colors"
              >
                Go to Staff Sign In
              </Link>
            </div>
          )}

          {stage === 'set_password' && inviteMeta && (
            <form onSubmit={handleAccept} className="space-y-4">
              <div>
                <h2 className="font-display text-[26px] font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Welcome, {inviteMeta.name}
                </h2>
                <p className="mt-1.5 text-xs text-[#616161] dark:text-[#93939f]">
                  Activating <span className="font-mono text-[#17171c] dark:text-white">{inviteMeta.email}</span> with role{' '}
                  <span className="font-mono text-[#003c33] dark:text-[#edfce9]">{inviteMeta.role_id}</span>.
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
                {busy ? 'Saving...' : 'Save Password & Continue to MFA'}
              </button>
            </form>
          )}

          {stage === 'mfa_enroll' && (
            <form onSubmit={handleEnrollConfirm} className="space-y-4">
              <div>
                <h2 className="font-display text-[26px] font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                  Enroll Mandatory TOTP MFA
                </h2>
                <p className="mt-1.5 text-xs text-[#616161] dark:text-[#93939f]">
                  Scan this QR code with your authenticator app, then enter the 6-digit code to finish activation.
                </p>
              </div>
              <ErrorBanner message={error} />
              <div className="rounded-[12px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/60 dark:bg-[#17171c] p-4 flex flex-col items-center gap-2.5">
                <div className="rounded-[8px] bg-white p-2.5 border border-[#d9d9dd] shadow-sm">
                  <QrCode value={totpUri} size={184} label="TOTP Authenticator QR Code" />
                </div>
              </div>
              <div className="rounded-[8px] bg-[#071829] text-white p-3.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-mono text-[10px] uppercase tracking-[0.04em] text-[#93939f]">
                    Manual Key (Base32)
                  </div>
                  <button
                    type="button"
                    onClick={handleCopySecret}
                    className="inline-flex items-center gap-1 rounded-[20px] border border-white/20 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.03em] text-[#edfce9] hover:bg-white/10"
                  >
                    {copiedSecret ? <><Check className="w-3 h-3" /> Copied</> : <><Copy className="w-3 h-3" /> Copy Key</>}
                  </button>
                </div>
                <div className="font-mono text-xs tracking-[0.08em] text-[#edfce9] break-all select-all">
                  {totpSecret}
                </div>
              </div>
              <div>
                <label className="block font-mono text-[11px] uppercase tracking-[0.03em] mb-1">
                  6-Digit Verification Code
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="123456"
                  required
                  className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono text-base tracking-[0.25em]"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium"
              >
                {busy ? 'Activating...' : 'Verify & Activate MFA'}
              </button>
            </form>
          )}

          {stage === 'mfa_verify' && (
            <form onSubmit={handleMfaVerify} className="space-y-4">
              <div>
                <h2 className="font-display text-[26px] font-normal text-[#17171c] dark:text-white">
                  MFA Verification
                </h2>
                <p className="mt-1.5 text-xs text-[#616161] dark:text-[#93939f]">
                  Password updated. Enter your 6-digit authenticator code to sign in.
                </p>
              </div>
              <ErrorBanner message={error} />
              {!useRecovery ? (
                <div className="relative">
                  <KeyRound className="w-4 h-4 text-[#616161] absolute left-3 top-2.5" />
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))}
                    placeholder="000000"
                    required
                    className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] pl-9 pr-3 py-2 font-mono text-base tracking-[0.25em]"
                  />
                </div>
              ) : (
                <input
                  type="text"
                  value={recoveryInput}
                  onChange={(e) => setRecoveryInput(e.target.value)}
                  placeholder="XXXX-XXXX"
                  required
                  className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono text-sm uppercase"
                />
              )}
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-[32px] bg-[#17171c] hover:bg-[#003c33] text-white py-3 text-sm font-medium"
              >
                {busy ? 'Signing in...' : 'Verify & Enter Console'}
              </button>
              <button
                type="button"
                onClick={() => setUseRecovery((v) => !v)}
                className="w-full text-center text-xs text-[#1863dc] hover:underline"
              >
                {useRecovery ? 'Use 6-digit TOTP app instead' : 'Use one-time recovery code'}
              </button>
            </form>
          )}

          {stage === 'recovery_codes' && (
            <div className="space-y-4">
              <h2 className="font-display text-[24px] font-normal text-[#17171c] dark:text-white">
                Save Recovery Codes
              </h2>
              <p className="text-xs text-[#616161] dark:text-[#93939f]">
                These one-time codes are shown once. Save them in a password manager before continuing.
              </p>
              <div className="grid grid-cols-2 gap-2 rounded-[8px] bg-[#071829] p-4 font-mono text-xs text-[#edfce9]">
                {recoveryCodes.map((c) => (
                  <div key={c} className="select-all">
                    {c}
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={finishRecoveryReveal}
                className="w-full rounded-[32px] bg-[#003c33] hover:bg-[#17171c] text-white py-3 text-sm font-medium"
              >
                I Saved These Codes — Enter Console
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
