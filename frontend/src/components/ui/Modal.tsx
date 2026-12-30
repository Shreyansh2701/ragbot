import React, { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: React.ReactNode;
  variant?: 'center' | 'drawer';
  size?: 'sm' | 'md' | 'lg';
  headerActions?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

const SIZE_CLASSES: Record<NonNullable<ModalProps['size']>, string> = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-2xl',
};

export const Modal: React.FC<ModalProps> = ({
  open,
  onClose,
  title,
  subtitle,
  variant = 'center',
  size = 'md',
  headerActions,
  footer,
  children,
}) => {
  const titleId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;

    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    const focusTimer = window.setTimeout(() => {
      closeButtonRef.current?.focus();
    }, 0);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        onCloseRef.current();
        return;
      }

      if (event.key !== 'Tab' || !containerRef.current) return;

      const focusable = Array.from(
        containerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
      ).filter((el) => el.offsetParent !== null || el === document.activeElement);

      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !containerRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !containerRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };

    window.addEventListener('keydown', handleKeyDown, true);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener('keydown', handleKeyDown, true);
      if (previousFocusRef.current && document.contains(previousFocusRef.current)) {
        previousFocusRef.current.focus();
      }
    };
  }, [open]);

  if (!open) return null;

  const isDrawer = variant === 'drawer';

  return (
    <div
      className={`fixed inset-0 z-50 flex bg-black/50 dark:bg-black/70 backdrop-blur-[1px] ${
        isDrawer ? 'justify-end' : 'items-center justify-center p-3 sm:p-4'
      }`}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={
          isDrawer
            ? `flex h-full w-full flex-col border-l border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#f2f2f2] shadow-[0_24px_48px_rgba(0,0,0,0.2)] ${SIZE_CLASSES[size]}`
            : `flex max-h-[90dvh] w-full flex-col rounded-[16px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#f2f2f2] shadow-[0_24px_48px_rgba(0,0,0,0.2)] ${SIZE_CLASSES[size]}`
        }
      >
        <div className="flex items-start justify-between gap-3 border-b border-[#e5e7eb] dark:border-[#2c2c35] px-4 py-3.5 sm:px-6 sm:py-4">
          <div className="min-w-0">
            <h2
              id={titleId}
              className="font-display text-lg font-normal leading-snug text-[#17171c] dark:text-white break-words"
            >
              {title}
            </h2>
            {subtitle && (
              <div className="mt-0.5 text-xs text-[#555562] dark:text-[#b4b4c0]">{subtitle}</div>
            )}
          </div>
          <div className="flex items-center gap-1.5 flex-shrink-0">
            {headerActions}
            <button
              ref={closeButtonRef}
              type="button"
              onClick={onClose}
              aria-label={`Close ${title}`}
              className="rounded-full p-1.5 text-[#555562] dark:text-[#b4b4c0] hover:bg-[#eeece7] dark:hover:bg-white/10 hover:text-[#17171c] dark:hover:text-white transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6 console-scroll">{children}</div>

        {footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[#e5e7eb] dark:border-[#2c2c35] px-4 py-3 sm:px-6">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
};
