import React, { useEffect } from 'react';
import { AlertCircle, CheckCircle2, Loader2, ShieldAlert, X } from 'lucide-react';

export const BrandMark: React.FC<{ className?: string; inverted?: boolean }> = ({
  className = 'w-6 h-6',
  inverted = false,
}) => (
  <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
    <rect
      x="2"
      y="2"
      width="28"
      height="28"
      rx="6"
      stroke={inverted ? '#edfce9' : '#003c33'}
      strokeWidth="2"
    />
    <path
      d="M9 16h14M16 9v14"
      stroke={inverted ? '#ffad9b' : '#ff7759'}
      strokeWidth="2"
      strokeLinecap="round"
    />
    <circle cx="16" cy="16" r="3" fill={inverted ? '#ffffff' : '#17171c'} />
  </svg>
);

export const StatusChip: React.FC<{ status: string }> = ({ status }) => {
  const s = (status || '').toLowerCase();
  let cls =
    'bg-[#eeece7] dark:bg-[#222229] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#363640]';
  if (
    ['active', 'ready', 'healthy', 'operational', 'pass', 'passing', 'verified', 'completed', 'delivered', 'paid', 'approved', 'applied', 'connected', 'resolved'].includes(s)
  ) {
    cls =
      'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border-[#003c33]/25 dark:border-[#489688]/40';
  } else if (
    ['trial', 'trialing', 'pending', 'pending_approval', 'queued', 'indexing', 'building', 'canary', 'preview', 'reviewing', 'in_progress', 'soft_suspended', 'degraded', 'warning', 'past_due', 'expiring', 'requested', 'open', 'waiting_on_customer', 'high'].includes(s)
  ) {
    cls =
      'bg-[#ffad9b]/25 dark:bg-[#ff7759]/15 text-[#17171c] dark:text-[#ffad9b] border-[#ff7759]';
  } else if (
    ['suspended', 'failed', 'fail', 'failing', 'revoked', 'critical', 'sev1', 'urgent', 'quarantined', 'blocked', 'rejected', 'deleted', 'destroyed', 'outage', 'expired', 'offboarded', 'canceled', 'void'].includes(s)
  ) {
    cls =
      'bg-[#fff5f5] dark:bg-[#b30000]/20 text-[#b30000] dark:text-[#ffad9b] border-[#b30000]/40';
  }
  return (
    <span
      className={`inline-flex items-center rounded-[30px] border px-2.5 py-0.5 font-mono text-[11px] leading-tight whitespace-nowrap ${cls}`}
    >
      {status}
    </span>
  );
};

export const PageHeader: React.FC<{
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between pb-5 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
    <div>
      <h1 className="font-display text-[28px] font-normal leading-[1.2] tracking-[-0.015em] text-[#17171c] dark:text-white">
        {title}
      </h1>
      {subtitle && (
        <p className="mt-1 text-sm text-[#616161] dark:text-[#93939f] max-w-3xl">{subtitle}</p>
      )}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export const StatTile: React.FC<{
  label: string;
  value: string | number;
  detail?: string;
  tone?: 'default' | 'good' | 'warn' | 'danger';
  onClick?: () => void;
}> = ({ label, value, detail, tone = 'default', onClick }) => {
  const accent =
    tone === 'good'
      ? 'text-[#003c33] dark:text-[#edfce9]'
      : tone === 'warn'
      ? 'text-[#9a3412] dark:text-[#ffad9b]'
      : tone === 'danger'
      ? 'text-[#b30000] dark:text-[#ff7759]'
      : 'text-[#17171c] dark:text-white';
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`text-left rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-4 transition-colors ${
        onClick ? 'hover:border-[#17171c] dark:hover:border-white/40 cursor-pointer' : ''
      }`}
    >
      <div className="font-mono text-[11px] uppercase tracking-[0.03em] text-[#616161] dark:text-[#93939f]">
        {label}
      </div>
      <div className={`mt-1.5 font-display text-2xl font-normal tabular-nums ${accent}`}>
        {value}
      </div>
      {detail && <div className="mt-1 text-xs text-[#616161] dark:text-[#93939f]">{detail}</div>}
    </Tag>
  );
};

export const Panel: React.FC<{
  title?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}> = ({ title, actions, children, className = '' }) => (
  <section
    className={`rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] ${className}`}
  >
    {(title || actions) && (
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5 border-b border-[#e5e7eb] dark:border-[#2c2c35]">
        {title && (
          <h2 className="text-sm font-medium text-[#17171c] dark:text-white">{title}</h2>
        )}
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
    )}
    <div className="p-5">{children}</div>
  </section>
);

export const LoadingSkeleton: React.FC<{ rows?: number }> = ({ rows = 4 }) => (
  <div className="space-y-3 animate-pulse" role="status" aria-label="Loading">
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="h-10 rounded-[6px] bg-[#eeece7] dark:bg-[#222229]" />
    ))}
  </div>
);

export const ErrorBanner: React.FC<{ message: string | null; onDismiss?: () => void }> = ({
  message,
  onDismiss,
}) => {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-3 rounded-[8px] border border-[#b30000] dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#b30000]/15 px-4 py-3 text-xs text-[#b30000] dark:text-[#ffad9b]"
    >
      <div className="flex items-start gap-2">
        <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button type="button" onClick={onDismiss} className="hover:opacity-75" aria-label="Dismiss">
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
};

export const SuccessBanner: React.FC<{ message: string | null; onDismiss?: () => void }> = ({
  message,
  onDismiss,
}) => {
  if (!message) return null;
  return (
    <div
      role="status"
      className="flex items-start justify-between gap-3 rounded-[8px] border border-[#003c33]/30 bg-[#edfce9] dark:bg-[#003c33] px-4 py-3 text-xs text-[#003c33] dark:text-[#edfce9]"
    >
      <div className="flex items-start gap-2">
        <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button type="button" onClick={onDismiss} className="hover:opacity-75" aria-label="Dismiss">
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
};

export const ModalDialog: React.FC<{
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}> = ({ open, onClose, title, children }) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="w-full max-w-lg rounded-[22px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-6 shadow-[0_24px_48px_rgba(0,0,0,0.18)] max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between gap-3 pb-3 border-b border-[#e5e7eb] dark:border-[#2c2c35]">
          <h3 className="font-display text-xl font-normal text-[#17171c] dark:text-white">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full p-1.5 text-[#616161] hover:bg-[#eeece7] dark:hover:bg-[#222229]"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
};

export const ConfirmActionModal: React.FC<{
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  expectedPhrase?: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: (payload: { reason: string; confirmation_phrase?: string }) => Promise<void>;
}> = ({
  open,
  onClose,
  title,
  description,
  expectedPhrase,
  confirmLabel = 'Confirm Action',
  danger = true,
  onConfirm,
}) => {
  const [reason, setReason] = React.useState('');
  const [phrase, setPhrase] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setReason('');
      setPhrase('');
      setErr(null);
    }
  }, [open]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (reason.trim().length < 4) {
      setErr('Please enter a reason (at least 4 characters).');
      return;
    }
    if (expectedPhrase && phrase.trim() !== expectedPhrase) {
      setErr(`Please type the exact confirmation phrase: ${expectedPhrase}`);
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await onConfirm({
        reason: reason.trim(),
        confirmation_phrase: expectedPhrase ? phrase.trim() : undefined,
      });
      onClose();
    } catch (error: unknown) {
      const ax = error as { response?: { data?: { detail?: string } } };
      setErr(ax.response?.data?.detail || 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalDialog open={open} onClose={onClose} title={title}>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="flex items-start gap-2.5 rounded-[8px] border border-[#ff7759]/50 bg-[#ffad9b]/15 p-3 text-xs text-[#212121] dark:text-[#f2f2f2]">
          <ShieldAlert className="w-4 h-4 text-[#ff7759] flex-shrink-0 mt-0.5" />
          <span>{description}</span>
        </div>

        <ErrorBanner message={err} />

        <div>
          <label className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5">
            Mandatory Audit Reason
          </label>
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            rows={2}
            placeholder="Ticket ID or operational justification..."
            className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 text-sm focus:border-[#9b60aa] focus:outline-none"
            required
          />
        </div>

        {expectedPhrase && (
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5">
              Type <code className="px-1.5 py-0.5 rounded bg-[#eeece7] dark:bg-[#222229] text-[#b30000] dark:text-[#ffad9b]">{expectedPhrase}</code> to confirm
            </label>
            <input
              type="text"
              value={phrase}
              onChange={(e) => setPhrase(e.target.value)}
              placeholder={expectedPhrase}
              className="w-full rounded-[4px] border border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#17171c] px-3 py-2 font-mono text-sm focus:border-[#9b60aa] focus:outline-none"
              required
            />
          </div>
        )}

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
            disabled={busy}
            className={`inline-flex items-center gap-1.5 rounded-[32px] px-5 py-2 text-xs font-medium text-white disabled:opacity-60 ${
              danger ? 'bg-[#b30000] hover:bg-[#8a0000]' : 'bg-[#17171c] hover:bg-[#003c33]'
            }`}
          >
            {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            <span>{confirmLabel}</span>
          </button>
        </div>
      </form>
    </ModalDialog>
  );
};

export type ActionButtonVariant = 'neutral' | 'info' | 'positive' | 'danger';

interface ActionButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ActionButtonVariant;
  loading?: boolean;
  icon?: React.ReactNode;
}

const ACTION_VARIANT_CLASSES: Record<ActionButtonVariant, string> = {
  neutral:
    'border-[#d9d9dd] dark:border-[#363640] bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#e5e7eb] hover:border-[#17171c] hover:bg-[#eeece7]/70 dark:hover:border-white/40 dark:hover:bg-[#222229]',
  info:
    'border-[#1863dc]/35 dark:border-[#6aa0f0]/40 bg-[#f1f5ff] dark:bg-[#1863dc]/15 text-[#103e8c] dark:text-[#9dc0f6] hover:bg-[#1863dc] hover:text-white hover:border-[#1863dc] dark:hover:bg-[#1863dc] dark:hover:text-white',
  positive:
    'border-[#003c33]/30 dark:border-[#489688]/50 bg-[#edfce9] dark:bg-[#003c33]/50 text-[#003c33] dark:text-[#edfce9] hover:bg-[#003c33] hover:text-white hover:border-[#003c33] dark:hover:bg-[#0a5448] dark:hover:text-white',
  danger:
    'border-[#b30000]/35 dark:border-[#ff7759]/45 bg-[#fff5f5] dark:bg-[#b30000]/15 text-[#b30000] dark:text-[#ffad9b] hover:bg-[#b30000] hover:text-white hover:border-[#b30000] dark:hover:bg-[#b30000] dark:hover:text-white',
};

export const ActionButton: React.FC<ActionButtonProps> = ({
  variant = 'neutral',
  loading = false,
  disabled = false,
  icon,
  children,
  className = '',
  type = 'button',
  ...props
}) => (
  <button
    type={type}
    disabled={disabled || loading}
    aria-busy={loading || undefined}
    className={`inline-flex items-center justify-center gap-1.5 rounded-[30px] border px-2.5 py-1 text-[11px] font-medium whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4c6ee6] focus-visible:ring-offset-1 dark:focus-visible:ring-offset-[#17171c] active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed ${ACTION_VARIANT_CLASSES[variant]} ${className}`}
    {...props}
  >
    {loading ? <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" /> : icon}
    <span>{children}</span>
  </button>
);

export const pillTabClass = (active: boolean) =>
  `rounded-[30px] px-3.5 py-1.5 text-xs transition-colors ${
    active
      ? 'bg-[#17171c] text-white dark:bg-[#003c33] dark:text-[#edfce9] border border-transparent dark:border-[#489688]/60 font-medium'
      : 'border border-[#d9d9dd] dark:border-[#363640] text-[#212121] dark:text-[#d9d9dd] hover:border-[#17171c] dark:hover:border-white/40'
  }`;

export const formatUsdCents = (cents: number | null | undefined) => {
  if (cents === null || cents === undefined) return '—';
  return `$${(cents / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
