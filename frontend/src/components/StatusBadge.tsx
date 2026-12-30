import React from 'react';
import { KBEnvironment, KBState, KnowledgeBase } from '../types';

export function getEffectiveKbState(kb: KnowledgeBase | null, kbsCount: number): KBState {
  if (kbsCount === 0 || !kb) return 'no_kb';
  return kb.state || 'empty';
}

export function isKbChatEnabled(kb: KnowledgeBase | null, kbsCount: number): boolean {
  if (kbsCount === 0 || !kb) return false;
  if (kb.state === 'ready' || kb.state === 'degraded') return true;
  if (kb.state === 'indexing') return kb.indexed_document_count > 0;
  return false;
}

export function isKbEmbeddable(kb: KnowledgeBase | null, kbsCount: number): boolean {
  if (kbsCount === 0 || !kb) return false;
  return kb.indexed_document_count > 0 || kb.state === 'ready' || kb.state === 'degraded';
}

export function getKbBadgeText(kb: KnowledgeBase | null, kbsCount: number): string {
  const state = getEffectiveKbState(kb, kbsCount);
  if (state === 'no_kb' || !kb) return 'No knowledge base';
  if (state === 'empty') return 'No documents indexed';
  if (state === 'indexing') {
    const done = kb.indexed_document_count;
    const total = Math.max(kb.document_count, 1);
    return `Indexing... (${done} of ${total})`;
  }
  if (state === 'ready') {
    const count = kb.indexed_document_count || kb.document_count;
    return `Ready · ${count} ${count === 1 ? 'document' : 'documents'}`;
  }
  if (state === 'degraded') return 'Some documents failed';
  return 'Indexing failed';
}

export const KBStateBadge: React.FC<{
  kb: KnowledgeBase | null;
  kbsCount: number;
  darkSurface?: boolean;
}> = ({ kb, kbsCount, darkSurface = false }) => {
  const state = getEffectiveKbState(kb, kbsCount);
  const label = getKbBadgeText(kb, kbsCount);

  const colorClass = (() => {
    if (state === 'ready') {
      return darkSurface
        ? 'bg-[#003c33] text-[#edfce9] border-white/20'
        : 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border-[#003c33]/20 dark:border-white/15';
    }
    if (state === 'indexing' || state === 'degraded') {
      return darkSurface
        ? 'bg-[#ff7759]/20 text-[#ffad9b] border-[#ff7759]/50'
        : 'bg-[#fff7ed] dark:bg-[#ff7759]/20 text-[#9a3412] dark:text-[#ffad9b] border-[#fb923c]/50';
    }
    if (state === 'failed') {
      return darkSurface
        ? 'bg-[#b30000]/30 text-[#ffad9b] border-[#ff7759]/60'
        : 'bg-[#fff5f5] dark:bg-[#b30000]/20 text-[#b30000] dark:text-[#ffad9b] border-[#b30000]/30';
    }
    return darkSurface
      ? 'bg-white/10 text-[#d9d9dd] border-white/15'
      : 'bg-[#eeece7] dark:bg-[#222229] text-[#616161] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35]';
  })();

  const dotClass =
    state === 'ready'
      ? 'bg-[#16a34a] dark:bg-[#4ade80]'
      : state === 'indexing' || state === 'degraded'
      ? 'bg-[#d97706] dark:bg-[#fbbf24]'
      : state === 'failed'
      ? 'bg-[#b30000] dark:bg-[#ff7759]'
      : 'bg-[#75758a] dark:bg-[#93939f]';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[30px] border px-2.5 py-0.5 font-mono text-[11px] tabular-nums ${colorClass}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${dotClass}`} />
      <span>{label}</span>
    </span>
  );
};

export const EnvironmentBadge: React.FC<{ environment: KBEnvironment; compact?: boolean }> = ({
  environment,
  compact = false,
}) => {
  const isLive = environment === 'live';
  return (
    <span
      className={`inline-flex items-center rounded-[30px] border font-mono uppercase tracking-[0.04em] ${
        compact ? 'px-1.5 py-0.5 text-[9px]' : 'px-2 py-0.5 text-[10px]'
      } ${
        isLive
          ? 'bg-[#003c33] text-[#edfce9] border-[#003c33]'
          : 'bg-[#eeece7] dark:bg-[#222229] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35]'
      }`}
    >
      {isLive ? 'live' : 'test'}
    </span>
  );
};

export const StatusDot: React.FC<{ state: KBState }> = ({ state }) => {
  const tooltip =
    state === 'ready'
      ? 'Ready'
      : state === 'indexing'
      ? 'Indexing in progress'
      : state === 'degraded'
      ? 'Some documents failed'
      : state === 'failed'
      ? 'Indexing failed'
      : 'Empty — no documents indexed';

  const color =
    state === 'ready'
      ? 'bg-[#16a34a]'
      : state === 'indexing' || state === 'degraded'
      ? 'bg-[#d97706]'
      : state === 'failed'
      ? 'bg-[#b30000]'
      : 'bg-[#93939f]';

  return <span className={`w-2 h-2 rounded-full flex-shrink-0 ${color}`} title={tooltip} aria-label={tooltip} />;
};
