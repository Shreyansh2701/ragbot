import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Bot,
  FileText,
  Mic,
  Plus,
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
import { EnvironmentBadge, KBStateBadge, getEffectiveKbState, isKbChatEnabled } from './StatusBadge';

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

export const ChatPanel: React.FC<ChatPanelProps> = ({
  kb,
  kbsCount,
  userEmail,
  messages,
  sending,
  queuedQueries = [],
  onRemoveQueuedQuery,
  onSendMessage,
  onResetChat,
  onSubmitFeedback,
  onOpenDocumentsErrors,
  onCloseMobile,
}) => {
  const { theme } = useTheme();
  const [inputQuery, setInputQuery] = useState('');
  const [feedbackOpenFor, setFeedbackOpenFor] = useState<string | null>(null);
  const [feedbackReason, setFeedbackReason] = useState<'wrong' | 'incomplete' | 'not_grounded' | 'other'>('wrong');
  const [feedbackComment, setFeedbackComment] = useState('');
  const [citationDrawer, setCitationDrawer] = useState<{
    source: SourceInfo;
    loading: boolean;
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

  const openCitation = async (source: SourceInfo) => {
    if (!kb) return;
    setCitationDrawer({ source, loading: true, content: null });
    try {
      const res = await kbApi.getDocumentContent(kb.id, source.file);
      setCitationDrawer({ source, loading: false, content: res.data });
    } catch {
      setCitationDrawer({ source, loading: false, content: null });
    }
  };

  return (
    <div
      data-testid="chat-panel"
      className="flex flex-col h-full bg-[#f7f6f2] dark:bg-[#111115] text-[#212121] dark:text-white transition-colors"
    >
      {/* Header */}
      <div className="px-4 py-3.5 bg-[#eeece7]/70 dark:bg-[#003c33] border-b border-[#d9d9dd] dark:border-white/10 flex items-center justify-between gap-2 transition-colors">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-[8px] bg-[#edfce9] dark:bg-white/15 border border-[#003c33]/20 dark:border-white/15 flex items-center justify-center text-[#003c33] dark:text-[#edfce9] flex-shrink-0">
            <Bot className="w-4 h-4" />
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
            className="w-7 h-7 rounded-full bg-white dark:bg-white/10 hover:bg-[#eeece7] dark:hover:bg-white/20 border border-[#d9d9dd] dark:border-transparent flex items-center justify-center text-[#212121] dark:text-white transition-colors"
            title="New Chat"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="xl:hidden w-7 h-7 rounded-full bg-white dark:bg-white/10 hover:bg-[#eeece7] dark:hover:bg-white/20 border border-[#d9d9dd] dark:border-transparent flex items-center justify-center text-[#212121] dark:text-white transition-colors"
              title="Close Chat"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Message Feed */}
      <div className="flex-1 p-4 overflow-y-auto space-y-4 console-scroll">
        {!chatEnabled && (
          <div className="rounded-[12px] border border-[#d9d9dd] dark:border-white/15 bg-white dark:bg-[#222229] p-4 text-xs text-[#4a4a55] dark:text-[#d9d9dd] space-y-2">
            <div className="flex items-center gap-2 text-[#17171c] dark:text-white font-medium">
              <AlertCircle className="w-4 h-4 text-[#b30000] dark:text-[#ffad9b] flex-shrink-0" />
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
                <div className="flex items-start gap-2 max-w-[86%]">
                  <div className="bg-[#003c33] border border-[#003c33] dark:border-white/15 text-white px-3.5 py-2.5 rounded-[16px] rounded-tr-[4px] text-xs leading-relaxed break-words">
                    {msg.content}
                  </div>
                  <div className="w-6 h-6 rounded-full bg-[#eeece7] dark:bg-white/10 border border-[#d9d9dd] dark:border-white/15 flex items-center justify-center text-[#17171c] dark:text-white text-[10px] font-medium flex-shrink-0 mt-0.5">
                    {userEmail ? userEmail.charAt(0).toUpperCase() : 'U'}
                  </div>
                </div>
                <span className="text-[10px] text-[#616161] dark:text-[#93939f] mt-1 mr-8">{msg.timestamp}</span>
              </div>
            );
          }

          if (msg.role === 'system') {
            return (
              <div key={msg.id} className="flex justify-center">
                <div className="max-w-[90%] rounded-[8px] border border-[#b30000]/35 dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#ff7759]/10 px-3 py-2 text-xs text-[#b30000] dark:text-[#ffad9b] text-center">
                  {msg.content}
                </div>
              </div>
            );
          }

          return (
            <div key={msg.id} className="flex flex-col items-start">
              <div className="flex items-start gap-2.5 max-w-[92%]">
                <div className="w-6 h-6 rounded-[6px] bg-[#003c33] border border-[#003c33]/20 dark:border-white/15 flex items-center justify-center text-[#edfce9] flex-shrink-0 mt-0.5">
                  <Bot className="w-3.5 h-3.5" />
                </div>
                <div className="bg-white dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/10 p-3.5 rounded-[16px] rounded-tl-[4px] text-xs text-[#212121] dark:text-[#f2f2f2] leading-relaxed space-y-2.5">
                  <div className="whitespace-pre-wrap">{msg.content}</div>

                  {/* CHAT-1: Clickable source file + chunk citations */}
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
                              onClick={() => openCitation(src)}
                              className="inline-flex items-center gap-1.5 px-2 py-1 rounded-[6px] bg-[#eeece7]/60 dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/15 hover:border-[#003c33] dark:hover:border-[#ffad9b] text-[11px] text-[#17171c] dark:text-white transition-colors"
                            >
                              <FileText className="w-3 h-3 text-[#003c33] dark:text-[#ffad9b]" />
                              <span className="truncate max-w-[140px]">{src.file}</span>
                              <span className="font-mono text-[10px] text-[#555562] dark:text-[#b4b4c0]">{chunkRef}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* CHAT-2: Thumbs up/down feedback */}
                  {msg.trace_id && (
                    <div className="pt-2 border-t border-[#e5e7eb] dark:border-white/10 space-y-2">
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] text-[#555562] dark:text-[#a8a8b3]">Helpful?</span>
                        <button
                          type="button"
                          aria-label="Thumbs up"
                          onClick={() => onSubmitFeedback(msg.id, msg.trace_id!, 'up')}
                          className={`p-1 rounded-[4px] transition-colors ${
                            msg.feedback?.rating === 'up'
                              ? 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9]'
                              : 'text-[#555562] dark:text-[#a8a8b3] hover:text-[#17171c] dark:hover:text-white'
                          }`}
                        >
                          <ThumbsUp className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          aria-label="Thumbs down"
                          onClick={() => {
                            setFeedbackOpenFor(feedbackOpenFor === msg.id ? null : msg.id);
                          }}
                          className={`p-1 rounded-[4px] transition-colors ${
                            msg.feedback?.rating === 'down'
                              ? 'bg-[#fff5f5] dark:bg-[#b30000]/40 text-[#b30000] dark:text-[#ffad9b]'
                              : 'text-[#555562] dark:text-[#a8a8b3] hover:text-[#17171c] dark:hover:text-white'
                          }`}
                        >
                          <ThumbsDown className="w-3 h-3" />
                        </button>
                        {msg.feedback && (
                          <span className="text-[10px] text-[#003c33] dark:text-[#edfce9]">Thanks for the feedback</span>
                        )}
                      </div>

                      {feedbackOpenFor === msg.id && (
                        <div className="p-2.5 rounded-[8px] bg-[#f7f6f2] dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/15 space-y-2">
                          <div className="flex flex-wrap gap-1.5">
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
                                onClick={() => setFeedbackReason(r.id)}
                                className={`px-2 py-0.5 rounded-[30px] text-[10px] border ${
                                  feedbackReason === r.id
                                    ? 'bg-[#ff7759] text-[#17171c] border-[#ff7759] font-medium'
                                    : 'border-[#d9d9dd] dark:border-white/20 text-[#212121] dark:text-[#d9d9dd]'
                                }`}
                              >
                                {r.label}
                              </button>
                            ))}
                          </div>
                          <input
                            type="text"
                            value={feedbackComment}
                            onChange={(e) => setFeedbackComment(e.target.value)}
                            placeholder="Optional comment..."
                            className="w-full bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-white/15 rounded-[4px] px-2 py-1 text-[11px] text-[#212121] dark:text-white"
                          />
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => setFeedbackOpenFor(null)}
                              className="px-2 py-1 text-[10px] text-[#555562] dark:text-[#b4b4c0]"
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
                  )}
                </div>
              </div>
              <span className="text-[10px] text-[#616161] dark:text-[#93939f] mt-1 ml-9">{msg.timestamp}</span>
            </div>
          );
        })}

        {sending && (
          <div className="flex items-center gap-2 text-xs text-[#003c33] dark:text-[#edfce9] pl-8">
            <span className="w-2 h-2 rounded-full bg-[#ff7759] animate-ping" />
            <span>Retrieving grounded context...</span>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Bottom Input Area */}
      <div className="p-4 border-t border-[#d9d9dd] dark:border-white/10 bg-white dark:bg-[#111115] transition-colors">
        {queuedQueries.length > 0 && (
          <div
            data-testid="chat-queue"
            role="status"
            aria-live="polite"
            className="mb-2.5 rounded-[10px] border border-[#003c33]/25 dark:border-[#edfce9]/20 bg-[#eeece7]/60 dark:bg-[#1b1b22] p-2.5 space-y-1.5"
          >
            <div className="flex items-center justify-between gap-2 text-[10px] font-mono uppercase tracking-[0.03em] text-[#003c33] dark:text-[#edfce9]">
              <span>Queued ({queuedQueries.length})</span>
              <span className="normal-case font-sans text-[#555562] dark:text-[#a8a8b3]">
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
                      className="p-0.5 rounded-[4px] text-[#555562] dark:text-[#93939f] hover:text-[#b30000] dark:hover:text-[#ffad9b] flex-shrink-0"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {(voice.isListening || voice.error) && (
          <div
            role="status"
            aria-live="polite"
            className={`mb-2.5 flex items-center gap-2 rounded-[8px] px-3 py-1.5 text-[11px] ${
              voice.error
                ? 'border border-[#b30000]/40 dark:border-[#ff7759]/50 bg-[#fff5f5] dark:bg-[#ff7759]/10 text-[#b30000] dark:text-[#ffad9b]'
                : 'border border-[#003c33]/30 dark:border-[#003c33] bg-[#edfce9] dark:bg-[#003c33]/40 text-[#003c33] dark:text-[#edfce9]'
            }`}
          >
            {voice.isListening && <span className="h-2 w-2 rounded-full bg-[#ff7759] animate-pulse flex-shrink-0" />}
            <span>{voice.error || 'Listening... Speak your question'}</span>
          </div>
        )}
        <form onSubmit={handleSubmit} className="flex items-end gap-2">
          <textarea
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
            name='chat-box'
            placeholder={
              !chatEnabled
                ? disabledHint
                : sending
                ? 'Ask a follow-up (will be queued)...'
                : 'Ask a question about your documents...'
            }
            className="flex-1 resize-none bg-[#f7f6f2] dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/15 focus:border-[#003c33] dark:focus:border-[#9b60aa] disabled:opacity-45 disabled:cursor-not-allowed rounded-[20px] py-2.5 px-4 text-xs text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] focus:outline-none transition-colors min-h-[38px] max-h-28 overflow-hidden leading-relaxed"
          />
          <button
            type="button"
            onClick={voice.toggleListening}
            disabled={!chatEnabled}
            aria-label={voice.isListening ? 'Stop voice input' : 'Start voice input'}
            className={`w-9 h-9 rounded-full flex items-center justify-center flex-shrink-0 transition-colors disabled:opacity-40 ${
              voice.isListening
                ? 'bg-[#ff7759] text-white'
                : 'bg-[#f7f6f2] dark:bg-[#222229] border border-[#d9d9dd] dark:border-white/15 text-[#555562] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white'
            }`}
          >
            {voice.isListening ? <Square className="w-3.5 h-3.5 fill-current" /> : <Mic className="w-3.5 h-3.5" />}
          </button>
          <button
            type="submit"
            disabled={!chatEnabled || !inputQuery.trim()}
            className="w-9 h-9 rounded-full bg-[#17171c] hover:bg-[#003c33] text-white dark:bg-white dark:hover:bg-[#edfce9] dark:text-[#17171c] disabled:opacity-40 flex items-center justify-center flex-shrink-0 transition-colors"
            aria-label={sending ? 'Queue query' : 'Send query'}
            title={sending ? 'Queue query' : 'Send query'}
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
        <p className="text-[10px] text-[#555562] dark:text-[#b4b4c0] text-center mt-2">
          {chatEnabled
            ? 'Answers are grounded strictly in indexed documents.'
            : disabledHint}
        </p>
      </div>

      {/* CHAT-1: Citation Passage Drawer */}
      {citationDrawer && (
        <div className="fixed inset-0 z-50 bg-black/50 flex justify-end">
          <div className="w-full max-w-lg bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-white border-l border-[#d9d9dd] dark:border-[#2c2c35] h-full p-6 flex flex-col overflow-y-auto">
            <div className="flex items-center justify-between pb-4 mb-4 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
              <div className="min-w-0">
                <h3 className="font-display text-xl font-normal truncate">
                  {citationDrawer.source.file}
                </h3>
                <p className="font-mono text-[11px] text-[#555562] dark:text-[#a8a8b3]">
                  Relevance {Math.round(citationDrawer.source.relevance_score * 100)}%
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCitationDrawer(null)}
                className="p-1 rounded-full text-[#555562] hover:bg-[#eeece7] dark:hover:bg-white/10"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {citationDrawer.source.excerpt && (
              <div className="mb-4 p-3.5 rounded-[8px] bg-[#edfce9] dark:bg-[#003c33] border border-[#003c33]/25 text-xs leading-relaxed">
                <div className="font-mono text-[10px] uppercase mb-1 text-[#003c33] dark:text-[#edfce9]">
                  Cited passage
                </div>
                <p className="whitespace-pre-wrap text-[#17171c] dark:text-white">
                  {citationDrawer.source.excerpt}
                </p>
              </div>
            )}

            {citationDrawer.loading ? (
              <p className="text-xs text-[#555562] animate-pulse">Loading source document...</p>
            ) : citationDrawer.content?.chunks && citationDrawer.content.chunks.length > 0 ? (
              <div className="space-y-2.5">
                <div className="font-mono text-[10px] uppercase text-[#555562] dark:text-[#a8a8b3]">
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
                      className={`p-3 rounded-[8px] border text-xs whitespace-pre-wrap ${
                        isHighlighted
                          ? 'bg-[#edfce9]/80 dark:bg-[#003c33]/60 border-[#003c33] text-[#17171c] dark:text-white'
                          : 'bg-[#eeece7]/40 dark:bg-[#111115] border-[#d9d9dd] dark:border-[#2c2c35]'
                      }`}
                    >
                      <div className="font-mono text-[10px] text-[#555562] dark:text-[#a8a8b3] mb-1">
                        Chunk {c.chunk_index}
                      </div>
                      {c.text}
                    </div>
                  );
                })}
              </div>
            ) : citationDrawer.content?.raw_text ? (
              <pre className="text-xs whitespace-pre-wrap font-sans bg-[#eeece7]/40 dark:bg-[#111115] p-3 rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35]">
                {citationDrawer.content.raw_text}
              </pre>
            ) : (
              <p className="text-xs text-[#555562]">Full document preview unavailable.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
