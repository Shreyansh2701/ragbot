import React, { useEffect, useState, useRef } from 'react';
import { chatApi, kbApi, uploadApi } from '../api/client';
import { KnowledgeBase, ChatMessage } from '../types';
import {
  Send,
  Paperclip,
  Bot,
  User as UserIcon,
  BookOpen,
  ChevronDown,
  ChevronUp,
  FileText,
  Mic,
  Square,
} from 'lucide-react';
import { BrandMark } from '../components/BrandMark';
import { ThemeToggle } from '../components/ThemeToggle';
import { useVoiceInput } from '../hooks/useVoiceInput';

export const ChatPage: React.FC = () => {
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [selectedKbId, setSelectedKbId] = useState<string>('');
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'bot',
      content: "Hello! I'm your AI Assistant. Select a knowledge base above to start asking questions grounded in your documents.",
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    },
  ]);
  const [inputQuery, setInputQuery] = useState('');
  const [sending, setSending] = useState(false);
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const voice = useVoiceInput({
    value: inputQuery,
    onChange: setInputQuery,
  });

  useEffect(() => {
    const loadKbs = async () => {
      try {
        const res = await kbApi.list();
        setKbs(res.data);
        if (res.data.length > 0) {
          setSelectedKbId(res.data[0].id);
        }
      } catch (err) {
        console.error('Failed to load knowledge bases', err);
      }
    };
    loadKbs();
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages, sending]);

  useEffect(() => {
    const el = chatInputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }, [inputQuery]);

  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputQuery.trim() || sending) return;

    if (!selectedKbId) {
      alert('Please select or create a knowledge base first.');
      return;
    }

    if (voice.isListening) {
      voice.stopListening({ abort: true });
    }
    voice.clearError();

    const queryText = inputQuery.trim();
    const history = messages
      .filter((m) => (m.role === 'user' || m.role === 'bot') && m.id !== 'welcome')
      .slice(-6)
      .map((m) => ({
        role: (m.role === 'bot' ? 'assistant' : 'user') as 'user' | 'assistant',
        content: m.content.slice(0, 4000),
      }));

    setInputQuery('');

    const userMessage: ChatMessage = {
      id: String(Date.now()),
      role: 'user',
      content: queryText,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, userMessage]);
    setSending(true);

    try {
      const res =
        history.length > 0
          ? await chatApi.send(queryText, selectedKbId, undefined, history)
          : await chatApi.send(queryText, selectedKbId);
      const botMessage: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'bot',
        content: res.data.answer,
        sources: res.data.sources,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, botMessage]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      const errorMessage: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'system',
        content: `Error: ${axiosErr.response?.data?.detail || 'Failed to get answer from chatbot.'}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setSending(false);
    }
  };

  const handleDirectUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0 || !selectedKbId) return;

    const file = files[0];
    const kbObj = kbs.find((k) => k.id === selectedKbId);

    const pendingMsg: ChatMessage = {
      id: String(Date.now()),
      role: 'system',
      content: `Ingesting "${file.name}" into "${kbObj?.display_name || 'selected KB'}"...`,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };
    setMessages((prev) => [...prev, pendingMsg]);

    try {
      const res = await uploadApi.upload(file, selectedKbId);
      const successMsg: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'system',
        content: `Successfully indexed "${res.data.file}" (${res.data.chunks} chunks).`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, successMsg]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      const failMsg: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'system',
        content: `Upload failed: ${axiosErr.response?.data?.detail || 'Unknown error'}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, failMsg]);
    } finally {
      e.target.value = '';
    }
  };

  const toggleSource = (msgId: string) => {
    setExpandedSources((prev) => ({ ...prev, [msgId]: !prev[msgId] }));
  };

  const activeKbName = kbs.find((k) => k.id === selectedKbId)?.display_name || 'None selected';

  return (
    <div className="mx-auto flex h-[calc(100vh-56px)] max-w-5xl flex-col p-4 sm:p-6 lg:p-8 bg-white dark:bg-[#17171c] transition-colors">
      <div className="flex flex-1 flex-col overflow-hidden rounded-[22px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35]">
        {/* Header (Deep Enterprise Green) */}
        <div className="flex flex-wrap items-center justify-between border-b border-white/10 bg-[#003c33] px-6 py-4 text-white gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-[8px] bg-white/15 border border-white/15">
              <BrandMark className="h-5 w-5" inverted />
            </div>
            <div>
              <h2 className="font-display text-base font-normal tracking-[-0.01em] text-white">
                AI Assistant
              </h2>
              <div className="flex items-center gap-1.5 text-xs text-[#edfce9]">
                <span className="h-2 w-2 rounded-full bg-[#edfce9]" />
                <span>KB: {activeKbName}</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            {/* KB selector */}
            <div className="flex items-center gap-2 rounded-[30px] border border-white/20 bg-white/10 px-3 py-1.5">
              <BookOpen className="h-3.5 w-3.5 text-[#edfce9]" />
              <select
                value={selectedKbId}
                onChange={(e) => setSelectedKbId(e.target.value)}
                className="bg-transparent text-xs font-medium text-white outline-none cursor-pointer"
              >
                {kbs.map((kb) => (
                  <option key={kb.id} value={kb.id} className="text-[#212121] bg-white">
                    {kb.display_name} ({kb.vectors_count} pts)
                  </option>
                ))}
                {kbs.length === 0 && (
                  <option value="" className="text-[#212121] bg-white">
                    No Knowledge Bases
                  </option>
                )}
              </select>
            </div>

            {/* Quick Upload Button */}
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.pdf,.docx,.txt,.md"
              className="hidden"
              onChange={handleDirectUpload}
            />
            <button
              onClick={() => fileInputRef.current?.click()}
              className="flex items-center gap-1.5 rounded-[32px] bg-white px-3.5 py-1.5 text-xs font-medium text-[#17171c] transition-colors hover:bg-[#edfce9]"
            >
              <Paperclip className="h-3.5 w-3.5" />
              <span>Ingest Doc</span>
            </button>

            <ThemeToggle compact />
          </div>
        </div>

        {/* Messages Feed */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4 bg-white dark:bg-[#17171c]">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex gap-3 ${
                msg.role === 'user'
                  ? 'justify-end'
                  : msg.role === 'system'
                  ? 'justify-center'
                  : 'justify-start'
              }`}
            >
              {msg.role === 'bot' && (
                <div className="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[#003c33] text-white flex-shrink-0">
                  <Bot className="h-4 w-4" />
                </div>
              )}

              {msg.role === 'system' ? (
                <div className="max-w-md rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7] dark:bg-[#222229] px-4 py-2 text-center text-xs font-medium text-[#17171c] dark:text-[#f2f2f2]">
                  {msg.content}
                </div>
              ) : (
                <div
                  className={`max-w-[78%] rounded-[16px] px-4 py-3 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-[#17171c] dark:bg-[#003c33] text-white rounded-br-[4px]'
                      : 'bg-[#eeece7] dark:bg-[#222229] text-[#212121] dark:text-[#f2f2f2] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-bl-[4px]'
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.content}</p>

                  {msg.sources && msg.sources.length > 0 && (
                    <div className="mt-3 border-t border-[#d9d9dd] dark:border-white/10 pt-2">
                      <button
                        onClick={() => toggleSource(msg.id)}
                        className="flex items-center gap-1 text-xs font-medium text-[#1863dc] dark:text-[#ffad9b] hover:text-[#17171c] dark:hover:text-[#ff7759] transition-colors"
                      >
                        <FileText className="h-3 w-3" />
                        <span>{msg.sources.length} Source Document(s) Cited</span>
                        {expandedSources[msg.id] ? (
                          <ChevronUp className="h-3 w-3" />
                        ) : (
                          <ChevronDown className="h-3 w-3" />
                        )}
                      </button>

                      {expandedSources[msg.id] && (
                        <div className="mt-2 space-y-1.5 rounded-[8px] bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-white/10 p-2.5 text-xs text-[#616161] dark:text-[#93939f]">
                          {msg.sources.map((src, idx) => (
                            <div
                              key={idx}
                              className="flex items-center justify-between border-b border-[#e5e7eb] dark:border-white/10 last:border-0 pb-1 last:pb-0"
                            >
                              <span className="font-medium text-[#17171c] dark:text-white truncate max-w-[200px]">
                                {src.file}
                              </span>
                              <span className="font-mono text-[11px] tabular-nums text-[#003c33] dark:text-[#edfce9] bg-[#edfce9] dark:bg-[#003c33] px-1.5 py-0.5 rounded-[4px]">
                                {(src.relevance_score * 100).toFixed(0)}%
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <span
                    className={`mt-1.5 block text-[10px] text-right ${
                      msg.role === 'user' ? 'text-white/70' : 'text-[#616161] dark:text-[#93939f]'
                    }`}
                  >
                    {msg.timestamp}
                  </span>
                </div>
              )}

              {msg.role === 'user' && (
                <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[#17171c] dark:bg-[#003c33] text-white flex-shrink-0">
                  <UserIcon className="h-4 w-4" />
                </div>
              )}
            </div>
          ))}

          {sending && (
            <div className="flex items-center gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[#003c33] text-white">
                <Bot className="h-4 w-4" />
              </div>
              <div className="flex items-center gap-1.5 rounded-[16px] bg-[#eeece7] dark:bg-[#222229] border border-[#d9d9dd] dark:border-[#2c2c35] px-4 py-3">
                <span className="h-2 w-2 animate-bounce rounded-full bg-[#003c33] dark:bg-[#edfce9] [animation-delay:-0.3s]" />
                <span className="h-2 w-2 animate-bounce rounded-full bg-[#003c33] dark:bg-[#edfce9] [animation-delay:-0.15s]" />
                <span className="h-2 w-2 animate-bounce rounded-full bg-[#003c33] dark:bg-[#edfce9]" />
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Bar */}
        <form onSubmit={handleSendMessage} className="border-t border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] p-4">
          {(voice.isListening || voice.error) && (
            <div
              role="status"
              aria-live="polite"
              className={`mb-2.5 flex items-center gap-2 rounded-[8px] px-3 py-1.5 text-xs ${
                voice.error
                  ? 'border border-[#b30000]/30 bg-[#fff5f5] dark:bg-[#b30000]/15 text-[#b30000] dark:text-[#ffad9b]'
                  : 'border border-[#003c33]/20 bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9]'
              }`}
            >
              {voice.isListening && (
                <span className="h-2 w-2 rounded-full bg-[#ff7759] animate-pulse flex-shrink-0" />
              )}
              <span>{voice.error || 'Listening... Speak your question'}</span>
            </div>
          )}
          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              title="Attach document to active knowledge base"
              className="flex h-11 w-11 items-center justify-center rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-[#616161] dark:text-[#93939f] transition-colors hover:border-[#17171c] dark:hover:border-white/50 hover:text-[#17171c] dark:hover:text-white flex-shrink-0"
            >
              <Paperclip className="h-4 w-4" />
            </button>
            <textarea
              ref={chatInputRef}
              rows={1}
              value={inputQuery}
              onChange={(e) => {
                if (voice.isListening) {
                  voice.stopListening();
                }
                if (voice.error) {
                  voice.clearError();
                }
                setInputQuery(e.target.value);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSendMessage();
                }
              }}
              placeholder={`Ask anything about ${activeKbName}...`}
              className="flex-1 resize-none rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115] px-4 py-2.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] outline-none transition-colors focus:border-[#9b60aa] focus:ring-2 focus:ring-[#4c6ee6]/20 min-h-[44px] max-h-32 overflow-y-auto"
            />
            <button
              type="button"
              onClick={voice.toggleListening}
              disabled={sending}
              aria-label={voice.isListening ? 'Stop voice input' : 'Start voice input'}
              aria-pressed={voice.isListening}
              title={
                voice.isListening
                  ? 'Stop listening'
                  : voice.isSupported
                  ? 'Speak your question'
                  : 'Voice input is not supported in this browser'
              }
              className={`flex h-11 w-11 items-center justify-center rounded-full flex-shrink-0 transition-colors disabled:opacity-40 ${
                voice.isListening
                  ? 'bg-[#ff7759] text-white ring-2 ring-[#ff7759]/35 animate-pulse'
                  : 'border border-[#d9d9dd] dark:border-[#2c2c35] text-[#616161] dark:text-[#93939f] hover:border-[#17171c] dark:hover:border-white/50 hover:text-[#17171c] dark:hover:text-white'
              } ${!voice.isSupported ? 'opacity-60' : ''}`}
            >
              {voice.isListening ? (
                <Square className="h-4 w-4 fill-current" />
              ) : (
                <Mic className="h-4 w-4" />
              )}
            </button>
            <button
              type="submit"
              disabled={sending || !inputQuery.trim()}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] transition-colors hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-40 flex-shrink-0"
              aria-label="Send message"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
