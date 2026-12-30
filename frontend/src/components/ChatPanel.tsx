import React, { useEffect, useId, useRef, useState } from 'react';
import {
  AlertCircle,
  Bot,
  Check,
  Copy,
  FileText,
  Mic,
  Plus,
  RefreshCw,
  Send,
  Square,
  ThumbsDown,
  ThumbsUp,
  X,
} from 'lucide-react';
import { kbApi } from '../api/client';
import { ChatMessage, DocumentContentResponse, KnowledgeBase, SourceInfo } from '../types';
import { useTheme } from '../context/ThemeContext';
import { useVoiceInput } from '../hooks/useVoiceInput';
import { copyToClipboard } from '../utils/clipboard';
import { EnvironmentBadge, KBStateBadge, getEffectiveKbState, isKbChatEnabled } from './StatusBadge';
import { MarkdownContent } from './ui/MarkdownContent';
import { Modal } from './ui/Modal';

export interface QueuedChatQuery {
  id: string;
  text: string;
}

interface ChatPanelProps {
  kb: KnowledgeBase | null;
  kbsCount: number;
  userEmail?: string;
  messages: ChatMessage[];
  sending: boolean;
  queuedQueries?: QueuedChatQuery[];
  onRemoveQueuedQuery?: (id: string) => void;
  onSendMessage: (query: string) => Promise<void> | void;
  onRetryMessage?: (errorMessageId: string, query: string) => Promise<void> | void;
  onResetChat: () => void;
  onSubmitFeedback: (
    msgId: string,
    traceId: string,
    rating: 'up' | 'down',
    reasonCode?: 'wrong' | 'incomplete' | 'not_grounded' | 'other',
    comment?: string
  ) => Promise<void>;
  onOpenDocumentsErrors?: () => void;
  onCloseMobile?: () => void;
}

function getLoadingStatusCopy(elapsedSeconds: number): string {
  if (elapsedSeconds >= 10) {
    return 'This is taking longer than usual. Thanks for waiting...';
  }
  if (elapsedSeconds >= 4) {
    return 'Still working on your answer...';
  }
  return 'Searching your documents...';
}

export const ChatPanel: React.FC<ChatPanelProps> = ({
  kb,
  kbsCount,
  userEmail,
  messages,
  sending,
  queuedQueries = [],
  onRemoveQueuedQuery,
  onSendMessage,
  onRetryMessage,
  onResetChat,
  onSubmitFeedback,
  onOpenDocumentsErrors,
  onCloseMobile,
}) => {
  const { theme } = useTheme();
  const chatInputId = useId();
  const feedbackCommentId = useId();

  const [inputQuery, setInputQuery] = useState('');
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null);
  const [feedbackOpenFor, setFeedbackOpenFor] = useState<string | null>(null);
  const [feedbackReason, setFeedbackReason] = useState<'wrong' | 'incomplete' | 'not_grounded' | 'other'>('wrong');
  const [feedbackComment, setFeedbackComment] = useState('');
  const [citationDrawer, setCitationDrawer] = useState<{
    source: SourceInfo;
    loading: boolean;
    error: string | null;
    content: DocumentContentResponse | null;
  } | null>(null);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);

  const voice = useVoiceInput({
    value: inputQuery,
    onChange: setInputQuery,
  });

  const kbState = getEffectiveKbState(kb, kbsCount);
  const chatEnabled = isKbChatEnabled(kb, kbsCount);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages, sending]);

  useEffect(() => {
    if (!sending) {
      setElapsedSeconds(0);
      return;
    }
    setElapsedSeconds(0);
    const timer = window.setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [sending]);

  useEffect(() => {
    const el = chatInputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 112)}px`;
  }, [inputQuery]);

  const disabledHint = (() => {
    if (kbState === 'no_kb') return 'Create a knowledge base to start chatting';
    if (kbState === 'empty') return 'Upload a document to start chatting';
    if (kbState === 'indexing' && !chatEnabled) {
      return `Indexing in progress (${kb?.indexed_document_count || 0} of ${kb?.document_count || 0} ready)...`;
    }
    if (kbState === 'failed') return 'Indexing failed. Fix document errors before chatting.';
    return '';
  })();

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!chatEnabled || !inputQuery.trim()) return;
    if (voice.isListening) voice.stopListening({ abort: true });
    voice.clearError();
    const q = inputQuery.trim();
    setInputQuery('');
    void onSendMessage(q);
  };

  const handleCopyAnswer = async (msgId: string, content: string) => {
    const ok = await copyToClipboard(content);
    if (ok) {
      setCopiedMessageId(msgId);
      window.setTimeout(() => {
        setCopiedMessageId((curr) => (curr === msgId ? null : curr));
      }, 1800);
    }
  };

  const loadCitationContent = async (source: SourceInfo) => {
    if (!kb) return;
    setCitationDrawer({ source, loading: true, error: null, content: null });
    try {
      const res = await kbApi.getDocumentContent(kb.id, source.file);
      setCitationDrawer({ source, loading: false, error: null, content: res.data });
    } catch {
      setCitationDrawer({
        source,
        loading: false,
        error: 'Could not load the full source document.',
        content: null,
      });
    }
  };

  const handleRetry = (msg: ChatMessage) => {
    if (!msg.retryQuery || !chatEnabled) return;
    if (onRetryMessage) {
      void onRetryMessage(msg.id, msg.retryQuery);
      return;
    }
    void onSendMessage(msg.retryQuery);
  };

  return (
    <div
      data-testid="chat-panel"
      className="flex flex-col h-full min-w-0 bg-[#f7f6f2] dark:bg-[#111115] text-[#212121] dark:text-white transition-colors"
    >
      {/* Header */}
      <div className="px-3.5 py-3 sm:px-4 sm:py-3.5 bg-[#eeece7]/75 dark:bg-[#003c33] border-b border-[#d9d9dd] dark:border-white/10 flex items-center justify-between gap-2 transition-colors">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-[8px] bg-[#edfce9] dark:bg-white/15 border border-[#003c33]/20 dark:border-white/15 flex items-center justify-center text-[#003c33] dark:text-[#edfce9] flex-shrink-0">
            <Bot className="w-4 h-4" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-medium text-[#17171c] dark:text-white truncate">
                {String(kb?.pipeline_settings?.bot_title ?? '').trim() || 'AI Assistant'}
              </h2>
              {kb && <EnvironmentBadge environment={kb.environment} compact />}
            </div>
            <div className="mt-1">
              <KBStateBadge kb={kb} kbsCount={kbsCount} darkSurface={theme === 'dark'} />
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5 flex-shrink-0">
          <button
            type="button"
            onClick={onResetChat}
            className="w-8 h-8 rounded-full bg-white dark:bg-white/10 hover:bg-[#eeece7] dark:hover:bg-white/20 border border-[#d9d9dd] dark:border-transparent flex items-center justify-center text-[#212121] dark:text-white transition-colors"
            title="New Chat"
            aria-label="New chat"
          >
            <Plus className="w-4 h-4" aria-hidden="true" />
          </button>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="xl:hidden w-8 h-8 rounded-full bg-white dark:bg-white/10 hover:bg-[#eeece7] dark:hover:bg-white/20 border border-[#d9d9dd] dark:border-transparent flex items-center justify-center text-[#212121] dark:text-white transition-colors"
              title="Close Chat"
              aria-label="Close chat panel"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Message Feed */}
      <div
        role="log"
        aria-live="polite"
        aria-relevant="additions"
        aria-label="Conversation messages"
        className="flex-1 min-w-0 p-3.5 sm:p-4 overflow-y-auto space-y-4 console-scroll"
      >
        {!chatEnabled && (
          <div className="rounded-[12px] border border-[#d9d9dd] dark:border-white/15 bg-white dark:bg-[#222229] p-4 text-xs text-[#4a4a55] dark:text-[#d9d9dd] space-y-2">
            <div className="flex items-start gap-2 text-[#17171c] dark:text-white font-medium">
              <AlertCircle
                className="w-4 h-4 text-[#b30000] dark:text-[#ffad9b] flex-shrink-0 mt-0.5"
                aria-hidden="true"
              />
              <span>{disabledHint}</span>
            </div>
            {kbState === 'failed' && onOpenDocumentsErrors && (
              <button
                type="button"
                onClick={onOpenDocumentsErrors}
                className="text-[#b30000] dark:text-[#ffad9b] underline font-medium"
              >
                View document errors
              </button>
            )}
          </div>
        )}

        {messages.map((msg) => {
          if (msg.role === 'user') {
            return (
              <div key={msg.id} className="flex flex-col items-end">
                <div className="flex items-start gap-2 max-w-[90%] sm:max-w-[85%] min-w-0">
                  <div className="bg-[#003c33] border border-[#003c33] dark:border-white/15 text-white px-3.5 py-2.5 rounded-[14px] rounded-tr-[4px] text-xs leading-[1.55] whitespace-pre-wrap break-words min-w-0">
                    {msg.content}
                  </div>
                  <div
                    aria-hidden="true"
                    className="w-6 h-6 rounded-full bg-[#eeece7] dark:bg-white/10 border border-[#d9d9dd] dark:border-white/15 flex items-center justify-center text-[#17171c] dark:text-white text-[10px] font-medium flex-shrink-0 mt-0.5"
                  >
                    {userEmail ? userEmail.charAt(0).toUpperCase() : 'U'}
                  </div>
                </div>
                <span className="text-[10px] text-[#555562] dark:text-[#b4b4c0] mt-1 mr-8">
                  {msg.timestamp}
                </span>
              </div>
            );
          }

          if (msg.role === 'system') {
            return (
              <div key={msg.id} className="flex justify-center">
                <div
                  role="alert"
                  className="w-full max-w-[94%] rounded-[10px] border border-[#b30000]/40 dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#2a1618] px-3.5 py-2.5 text-xs text-[#990000] dark:text-[#ffc2b3] space-y-2"
                >
                  <div className="flex items-start gap-2">
                    <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" aria-hidden="true" />
                    <span className="leading-relaxed break-words">{msg.content}</span>
                  </div>
                  {msg.retryQuery && (
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={() => handleRetry(msg)}
                        disabled={!chatEnabled}
                        className="inline-flex items-center gap-1.5 rounded-[30px] border border-[#b30000]/40 dark:border-[#ffad9b]/50 bg-white dark:bg-[#17171c] px-3 py-1 text-[11px] font-medium text-[#990000] dark:text-[#ffc2b3] hover:bg-[#b30000] hover:text-white hover:border-[#b30000] dark:hover:bg-[#ff7759] dark:hover:text-[#17171c] disabled:opacity-45 transition-colors"
                      >
                        <RefreshCw className="w-3 h-3" aria-hidden="true" />
                        <span>Retry</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            );
          }

          const isCopied = copiedMessageId === msg.id;

          return (
            <div key={msg.id} className="flex flex-col items-start min-w-0">
              <div className="flex items-start gap-2.5 max-w-[95%] sm:max-w-[90%] min-w-0">
                <div
                  aria-hidden="true"
                  className="w-6 h-6 rounded-[6px] bg-[#003c33] border border-[#003c33]/20 dark:border-white/15 flex items-center justify-center text-[#edfce9] flex-shrink-0 mt-0.5"
                >
                  <Bot className="w-3.5 h-3.5" />
                </div>
                <div className="min-w-0 bg-white dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/10 p-3.5 rounded-[14px] rounded-tl-[4px] text-xs text-[#212121] dark:text-[#f2f2f2] space-y-2.5">
                  <MarkdownContent content={msg.content} />

                  {/* Source file + chunk citations */}
                  {msg.sources && msg.sources.length > 0 && (
                    <div className="pt-2.5 border-t border-[#e5e7eb] dark:border-white/10 space-y-1.5">
                      <div className="text-[10px] font-mono uppercase tracking-[0.03em] text-[#555562] dark:text-[#b4b4c0]">
                        Sources
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {msg.sources.map((src, idx) => {
                          const chunkRef =
                            src.location?.chunk_index !== undefined
                              ? `chunk ${String(src.location.chunk_index)}`
                              : src.location?.page !== undefined
                              ? `p.${String(src.location.page)}`
                              : src.location?.rows !== undefined
                              ? `rows ${String(src.location.rows)}`
                              : `#${idx + 1}`;
                          return (
                            <button
                              key={`${src.file}-${idx}`}
                              type="button"
                              onClick={() => void loadCitationContent(src)}
                              className="inline-flex items-center gap-1.5 px-2 py-1 rounded-[6px] bg-[#eeece7]/60 dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/15 hover:border-[#003c33] dark:hover:border-[#ffad9b] text-[11px] text-[#17171c] dark:text-white transition-colors"
                            >
                              <FileText
                                className="w-3 h-3 text-[#003c33] dark:text-[#ffad9b] flex-shrink-0"
                                aria-hidden="true"
                              />
                              <span className="truncate max-w-[140px]">{src.file}</span>
                              <span className="font-mono text-[10px] text-[#555562] dark:text-[#b4b4c0]">
                                {chunkRef}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Actions row: feedback + copy answer */}
                  <div className="pt-2 border-t border-[#e5e7eb] dark:border-white/10 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      {msg.trace_id ? (
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10px] text-[#555562] dark:text-[#b4b4c0]">
                            Helpful?
                          </span>
                          <button
                            type="button"
                            aria-label="Thumbs up"
                            aria-pressed={msg.feedback?.rating === 'up'}
                            onClick={() => void onSubmitFeedback(msg.id, msg.trace_id!, 'up')}
                            className={`p-1 rounded-[4px] transition-colors ${
                              msg.feedback?.rating === 'up'
                                ? 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9]'
                                : 'text-[#555562] dark:text-[#b4b4c0] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7]/60 dark:hover:bg-white/10'
                            }`}
                          >
                            <ThumbsUp className="w-3 h-3" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            aria-label="Thumbs down"
                            aria-pressed={msg.feedback?.rating === 'down'}
                            onClick={() => {
                              setFeedbackOpenFor(feedbackOpenFor === msg.id ? null : msg.id);
                            }}
                            className={`p-1 rounded-[4px] transition-colors ${
                              msg.feedback?.rating === 'down'
                                ? 'bg-[#fff5f5] dark:bg-[#b30000]/40 text-[#b30000] dark:text-[#ffad9b]'
                                : 'text-[#555562] dark:text-[#b4b4c0] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7]/60 dark:hover:bg-white/10'
                            }`}
                          >
                            <ThumbsDown className="w-3 h-3" aria-hidden="true" />
                          </button>
                          {msg.feedback && (
                            <span className="text-[10px] text-[#003c33] dark:text-[#edfce9]">
                              Thanks for the feedback
                            </span>
                          )}
                        </div>
                      ) : (
                        <span />
                      )}

                      {msg.id !== 'welcome' && (
                        <button
                          type="button"
                          onClick={() => void handleCopyAnswer(msg.id, msg.content)}
                          aria-label={isCopied ? 'Answer copied' : 'Copy answer'}
                          className="inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[10px] text-[#555562] dark:text-[#b4b4c0] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7]/60 dark:hover:bg-white/10 transition-colors"
                        >
                          {isCopied ? (
                            <>
                              <Check className="w-3 h-3 text-[#003c33] dark:text-[#edfce9]" aria-hidden="true" />
                              <span>Copied</span>
                            </>
                          ) : (
                            <>
                              <Copy className="w-3 h-3" aria-hidden="true" />
                              <span>Copy</span>
                            </>
                          )}
                        </button>
                      )}
                    </div>

                    {msg.trace_id && feedbackOpenFor === msg.id && (
                      <div className="p-2.5 rounded-[8px] bg-[#f7f6f2] dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/15 space-y-2">
                        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Feedback reason">
                          {(
                            [
                              { id: 'wrong', label: 'Wrong' },
                              { id: 'incomplete', label: 'Incomplete' },
                              { id: 'not_grounded', label: 'Not grounded' },
                              { id: 'other', label: 'Other' },
                            ] as const
                          ).map((r) => (
                            <button
                              key={r.id}
                              type="button"
                              role="radio"
                              aria-checked={feedbackReason === r.id}
                              onClick={() => setFeedbackReason(r.id)}
                              className={`px-2 py-0.5 rounded-[30px] text-[10px] border transition-colors ${
                                feedbackReason === r.id
                                  ? 'bg-[#ff7759] text-[#17171c] border-[#ff7759] font-medium'
                                  : 'border-[#d9d9dd] dark:border-white/20 text-[#212121] dark:text-[#d9d9dd]'
                              }`}
                            >
                              {r.label}
                            </button>
                          ))}
                        </div>
                        <label htmlFor={feedbackCommentId} className="sr-only">
                          Optional feedback comment
                        </label>
                        <input
                          id={feedbackCommentId}
                          type="text"
                          value={feedbackComment}
                          onChange={(e) => setFeedbackComment(e.target.value)}
                          placeholder="Optional comment..."
                          className="w-full bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-white/15 rounded-[4px] px-2 py-1 text-[11px] text-[#212121] dark:text-white placeholder-[#555562] dark:placeholder-[#93939f]"
                        />
                        <div className="flex justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => setFeedbackOpenFor(null)}
                            className="px-2 py-1 text-[10px] text-[#555562] dark:text-[#b4b4c0] hover:text-[#17171c] dark:hover:text-white"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              await onSubmitFeedback(
                                msg.id,
                                msg.trace_id!,
                                'down',
                                feedbackReason,
                                feedbackComment.trim() || undefined
                              );
                              setFeedbackOpenFor(null);
                              setFeedbackComment('');
                            }}
                            className="px-2.5 py-1 rounded-[30px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-[10px] font-medium"
                          >
                            Submit
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
              <span className="text-[10px] text-[#555562] dark:text-[#b4b4c0] mt-1 ml-9">
                {msg.timestamp}
              </span>
            </div>
          );
        })}

        {sending && (
          <div
            role="status"
            aria-live="polite"
            data-testid="chat-loading"
            className="flex items-start gap-2.5 max-w-[90%]"
          >
            <div
              aria-hidden="true"
              className="w-6 h-6 rounded-[6px] bg-[#003c33] border border-[#003c33]/20 dark:border-white/15 flex items-center justify-center text-[#edfce9] flex-shrink-0 mt-0.5"
            >
              <Bot className="w-3.5 h-3.5" />
            </div>
            <div className="w-full max-w-[260px] rounded-[14px] rounded-tl-[4px] border border-[#d9d9dd] dark:border-white/10 bg-white dark:bg-[#222229] p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2 text-[11px] text-[#003c33] dark:text-[#edfce9]">
                <span className="flex items-center gap-2 font-medium">
                  <span className="w-2 h-2 rounded-full bg-[#ff7759] animate-pulse flex-shrink-0" aria-hidden="true" />
                  <span>{getLoadingStatusCopy(elapsedSeconds)}</span>
                </span>
                {elapsedSeconds >= 4 && (
                  <span className="font-mono text-[10px] tabular-nums text-[#555562] dark:text-[#b4b4c0]">
                    {elapsedSeconds}s
                  </span>
                )}
              </div>
              <div className="space-y-1.5 animate-pulse" aria-hidden="true">
                <div className="h-2.5 w-11/12 rounded-[4px] bg-[#eeece7] dark:bg-white/10" />
                <div className="h-2.5 w-4/5 rounded-[4px] bg-[#eeece7] dark:bg-white/10" />
                <div className="h-2.5 w-2/3 rounded-[4px] bg-[#eeece7] dark:bg-white/10" />
              </div>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Bottom Input Area */}
      <div className="p-3.5 sm:p-4 border-t border-[#d9d9dd] dark:border-white/10 bg-white dark:bg-[#111115] transition-colors">
        {queuedQueries.length > 0 && (
          <div
            data-testid="chat-queue"
            role="status"
            aria-live="polite"
            className="mb-2.5 rounded-[10px] border border-[#003c33]/25 dark:border-[#edfce9]/20 bg-[#eeece7]/60 dark:bg-[#1b1b22] p-2.5 space-y-1.5"
          >
            <div className="flex items-center justify-between gap-2 text-[10px] font-mono uppercase tracking-[0.03em] text-[#003c33] dark:text-[#edfce9]">
              <span>Queued ({queuedQueries.length})</span>
              <span className="normal-case font-sans text-[#555562] dark:text-[#b4b4c0]">
                Sends automatically in order
              </span>
            </div>
            <ul className="space-y-1 max-h-24 overflow-y-auto console-scroll">
              {queuedQueries.map((item, idx) => (
                <li
                  key={item.id}
                  data-testid="chat-queue-item"
                  className="flex items-center justify-between gap-2 rounded-[6px] bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/10 px-2.5 py-1.5 text-[11px] text-[#212121] dark:text-[#f2f2f2]"
                >
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="font-mono text-[10px] text-[#003c33] dark:text-[#edfce9] flex-shrink-0">
                      #{idx + 1}
                    </span>
                    <span className="truncate">{item.text}</span>
                  </div>
                  {onRemoveQueuedQuery && (
                    <button
                      type="button"
                      onClick={() => onRemoveQueuedQuery(item.id)}
                      aria-label={`Remove queued question: ${item.text}`}
                      className="p-0.5 rounded-[4px] text-[#555562] dark:text-[#b4b4c0] hover:text-[#b30000] dark:hover:text-[#ffad9b] flex-shrink-0"
                    >
                      <X className="w-3 h-3" aria-hidden="true" />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {(voice.isListening || voice.error) && (
          <div
            role={voice.error ? 'alert' : 'status'}
            aria-live="polite"
            className={`mb-2.5 flex items-center gap-2 rounded-[8px] px-3 py-1.5 text-[11px] ${
              voice.error
                ? 'border border-[#b30000]/40 dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#2a1618] text-[#990000] dark:text-[#ffc2b3]'
                : 'border border-[#003c33]/30 dark:border-[#003c33] bg-[#edfce9] dark:bg-[#003c33]/40 text-[#003c33] dark:text-[#edfce9]'
            }`}
          >
            {voice.isListening && (
              <span className="h-2 w-2 rounded-full bg-[#ff7759] animate-pulse flex-shrink-0" aria-hidden="true" />
            )}
            <span>{voice.error || 'Listening... Speak your question'}</span>
          </div>
        )}
        <form onSubmit={handleSubmit} className="flex items-end gap-2">
          <label htmlFor={chatInputId} className="sr-only">
            Ask a question about your documents
          </label>
          <textarea
            id={chatInputId}
            ref={chatInputRef}
            rows={1}
            disabled={!chatEnabled}
            value={inputQuery}
            onChange={(e) => {
              if (voice.isListening) voice.stopListening();
              if (voice.error) voice.clearError();
              setInputQuery(e.target.value);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmit();
              }
            }}
            name="chat-box"
            placeholder={
              !chatEnabled
                ? disabledHint
                : sending
                ? 'Ask a follow-up (will be queued)...'
                : 'Ask a question about your documents...'
            }
            className="flex-1 min-w-0 resize-none bg-[#f7f6f2] dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/15 focus:border-[#003c33] dark:focus:border-[#9b60aa] disabled:opacity-45 disabled:cursor-not-allowed rounded-[20px] py-2.5 px-4 text-xs text-[#212121] dark:text-white placeholder-[#555562] dark:placeholder-[#93939f] focus:outline-none transition-colors min-h-[38px] max-h-28 overflow-hidden leading-relaxed"
          />
          <button
            type="button"
            onClick={voice.toggleListening}
            disabled={!chatEnabled}
            aria-label={voice.isListening ? 'Stop voice input' : 'Start voice input'}
            className={`w-9 h-9 rounded-full flex items-center justify-center flex-shrink-0 transition-colors disabled:opacity-40 ${
              voice.isListening
                ? 'bg-[#ff7759] text-[#17171c]'
                : 'bg-[#f7f6f2] dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/15 text-[#555562] dark:text-[#b4b4c0] hover:text-[#17171c] dark:hover:text-white'
            }`}
          >
            {voice.isListening ? (
              <Square className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
            ) : (
              <Mic className="w-3.5 h-3.5" aria-hidden="true" />
            )}
          </button>
          <button
            type="submit"
            disabled={!chatEnabled || !inputQuery.trim()}
            className="w-9 h-9 rounded-full bg-[#17171c] hover:bg-[#003c33] text-white dark:bg-white dark:hover:bg-[#edfce9] dark:text-[#17171c] disabled:opacity-40 flex items-center justify-center flex-shrink-0 transition-colors"
            aria-label={sending ? 'Queue query' : 'Send query'}
            title={sending ? 'Queue query' : 'Send query'}
          >
            <Send className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </form>
        <p className="text-[10px] text-[#555562] dark:text-[#b4b4c0] text-center mt-2">
          {chatEnabled
            ? 'Answers are grounded strictly in indexed documents.'
            : disabledHint}
        </p>
      </div>

      {/* Citation Passage Drawer */}
      <Modal
        open={Boolean(citationDrawer)}
        onClose={() => setCitationDrawer(null)}
        title={citationDrawer?.source.file || 'Source citation'}
        subtitle={
          citationDrawer
            ? `Relevance ${Math.round(citationDrawer.source.relevance_score * 100)}%`
            : undefined
        }
        variant="drawer"
        size="md"
      >
        {citationDrawer && (
          <div className="space-y-4">
            {citationDrawer.source.excerpt && (
              <div className="p-3.5 rounded-[8px] bg-[#edfce9] dark:bg-[#003c33] border border-[#003c33]/25 text-xs leading-relaxed">
                <div className="font-mono text-[10px] uppercase mb-1 text-[#003c33] dark:text-[#edfce9]">
                  Cited passage
                </div>
                <p className="whitespace-pre-wrap text-[#17171c] dark:text-white break-words">
                  {citationDrawer.source.excerpt}
                </p>
              </div>
            )}

            {citationDrawer.loading ? (
              <div role="status" className="space-y-2 animate-pulse" aria-label="Loading source document">
                <div className="h-3 w-1/3 rounded bg-[#eeece7] dark:bg-white/10" />
                <div className="h-16 w-full rounded-[8px] bg-[#eeece7] dark:bg-white/10" />
                <div className="h-16 w-full rounded-[8px] bg-[#eeece7] dark:bg-white/10" />
              </div>
            ) : citationDrawer.error ? (
              <div
                role="alert"
                className="rounded-[8px] border border-[#b30000]/35 dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#2a1618] p-3 text-xs text-[#990000] dark:text-[#ffc2b3] flex items-center justify-between gap-3"
              >
                <span>{citationDrawer.error}</span>
                <button
                  type="button"
                  onClick={() => void loadCitationContent(citationDrawer.source)}
                  className="inline-flex items-center gap-1 rounded-[30px] border border-[#b30000]/40 dark:border-[#ffad9b]/50 px-2.5 py-1 text-[11px] font-medium hover:bg-[#b30000] hover:text-white transition-colors flex-shrink-0"
                >
                  <RefreshCw className="w-3 h-3" aria-hidden="true" />
                  <span>Retry</span>
                </button>
              </div>
            ) : citationDrawer.content?.chunks && citationDrawer.content.chunks.length > 0 ? (
              <div className="space-y-2.5">
                <div className="font-mono text-[10px] uppercase text-[#555562] dark:text-[#b4b4c0]">
                  Document chunks ({citationDrawer.content.chunks.length})
                </div>
                {citationDrawer.content.chunks.map((c) => {
                  const isHighlighted =
                    citationDrawer.source.location?.chunk_index === c.chunk_index ||
                    (citationDrawer.source.excerpt &&
                      c.text.includes(citationDrawer.source.excerpt.slice(0, 80)));
                  return (
                    <div
                      key={c.chunk_index}
                      className={`p-3 rounded-[8px] border text-xs whitespace-pre-wrap break-words ${
                        isHighlighted
                          ? 'bg-[#edfce9]/80 dark:bg-[#003c33]/60 border-[#003c33] text-[#17171c] dark:text-white'
                          : 'bg-[#eeece7]/40 dark:bg-[#111115] border-[#d9d9dd] dark:border-[#2c2c35]'
                      }`}
                    >
                      <div className="font-mono text-[10px] text-[#555562] dark:text-[#b4b4c0] mb-1">
                        Chunk {c.chunk_index}
                      </div>
                      {c.text}
                    </div>
                  );
                })}
              </div>
            ) : citationDrawer.content?.raw_text ? (
              <pre className="text-xs whitespace-pre-wrap break-words font-sans bg-[#eeece7]/40 dark:bg-[#111115] p-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35]">
                {citationDrawer.content.raw_text}
              </pre>
            ) : (
              <p className="text-xs text-[#555562] dark:text-[#b4b4c0]">
                Full document preview unavailable.
              </p>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
};
