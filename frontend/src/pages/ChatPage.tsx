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
} from 'lucide-react';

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
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputQuery.trim() || sending) return;

    if (!selectedKbId) {
      alert('Please select or create a knowledge base first.');
      return;
    }

    const queryText = inputQuery.trim();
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
      const res = await chatApi.send(queryText, selectedKbId);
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
      content: `⏳ Ingesting "${file.name}" into "${kbObj?.display_name || 'selected KB'}"...`,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };
    setMessages((prev) => [...prev, pendingMsg]);

    try {
      const res = await uploadApi.upload(file, selectedKbId);
      const successMsg: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'system',
        content: `✅ Successfully indexed "${res.data.file}" (${res.data.chunks} chunks)!`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, successMsg]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      const failMsg: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'system',
        content: `❌ Upload failed: ${axiosErr.response?.data?.detail || 'Unknown error'}`,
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
    <div className="mx-auto flex h-[calc(100vh-56px)] max-w-5xl flex-col p-4 sm:p-6 lg:p-8">
      <div className="flex flex-1 flex-col overflow-hidden rounded-3xl bg-white shadow-xl shadow-orange-500/5 ring-1 ring-black/5">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between border-b border-gray-100 bg-gradient-to-r from-[#FF6A00] via-[#FF7A1A] to-[#FF5100] px-6 py-4 text-white shadow-sm gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-white/20 backdrop-blur-md text-lg shadow-inner">
              ⚡
            </div>
            <div>
              <h2 className="text-base font-black tracking-tight">AI Assistant</h2>
              <div className="flex items-center gap-1.5 text-xs text-white/90">
                <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]" />
                <span>KB: {activeKbName}</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {/* KB selector */}
            <div className="flex items-center gap-2 rounded-xl bg-white/20 px-3 py-1.5 backdrop-blur-md">
              <BookOpen className="h-4 w-4 text-white/80" />
              <select
                value={selectedKbId}
                onChange={(e) => setSelectedKbId(e.target.value)}
                className="bg-transparent text-xs font-bold text-white outline-none cursor-pointer"
              >
                {kbs.map((kb) => (
                  <option key={kb.id} value={kb.id} className="text-gray-900 bg-white">
                    {kb.display_name} ({kb.vectors_count} pts)
                  </option>
                ))}
                {kbs.length === 0 && <option value="">No Knowledge Bases</option>}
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
              className="flex items-center gap-1.5 rounded-xl bg-white px-3.5 py-1.5 text-xs font-bold text-orange-600 shadow-sm transition hover:bg-orange-50 active:scale-95"
            >
              <Paperclip className="h-3.5 w-3.5" />
              <span>Ingest Doc</span>
            </button>
          </div>
        </div>

        {/* Messages Feed */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4 bg-[#FDFBF9]">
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
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-100 text-orange-600 shadow-sm flex-shrink-0">
                  <Bot className="h-4 w-4" />
                </div>
              )}

              {msg.role === 'system' ? (
                <div className="max-w-md rounded-2xl border border-orange-200/60 bg-orange-50 px-4 py-2 text-center text-xs font-medium text-orange-800 shadow-sm">
                  {msg.content}
                </div>
              ) : (
                <div
                  className={`max-w-[78%] rounded-2xl px-4 py-3 text-sm shadow-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-gradient-to-tr from-[#FF6A00] to-[#FF5100] text-white rounded-br-none'
                      : 'bg-white text-gray-900 border border-gray-100 rounded-bl-none'
                  }`}
                >
                  <p className="whitespace-pre-wrap">{msg.content}</p>

                  {/* Sources citation section for bot responses */}
                  {msg.sources && msg.sources.length > 0 && (
                    <div className="mt-3 border-t border-gray-100 pt-2">
                      <button
                        onClick={() => toggleSource(msg.id)}
                        className="flex items-center gap-1 text-[11px] font-bold text-orange-600 hover:text-orange-700"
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
                        <div className="mt-2 space-y-1.5 rounded-xl bg-gray-50 p-2.5 text-xs text-gray-600">
                          {msg.sources.map((src, idx) => (
                            <div
                              key={idx}
                              className="flex items-center justify-between border-b border-gray-100 last:border-0 pb-1 last:pb-0"
                            >
                              <span className="font-semibold text-gray-800 truncate max-w-[200px]">
                                {src.file}
                              </span>
                              <span className="text-[10px] text-gray-400 font-mono">
                                Match: {(src.relevance_score * 100).toFixed(0)}%
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <span
                    className={`mt-1 block text-[10px] text-right ${
                      msg.role === 'user' ? 'text-white/70' : 'text-gray-400'
                    }`}
                  >
                    {msg.timestamp}
                  </span>
                </div>
              )}

              {msg.role === 'user' && (
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm flex-shrink-0">
                  <UserIcon className="h-4 w-4" />
                </div>
              )}
            </div>
          ))}

          {/* Typing Indicator */}
          {sending && (
            <div className="flex items-center gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-100 text-orange-600 shadow-sm">
                <Bot className="h-4 w-4" />
              </div>
              <div className="flex items-center gap-1.5 rounded-2xl bg-white border border-gray-100 px-4 py-3 shadow-sm">
                <span className="h-2 w-2 animate-bounce rounded-full bg-orange-500 [animation-delay:-0.3s]" />
                <span className="h-2 w-2 animate-bounce rounded-full bg-orange-500 [animation-delay:-0.15s]" />
                <span className="h-2 w-2 animate-bounce rounded-full bg-orange-500" />
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Bar */}
        <form onSubmit={handleSendMessage} className="border-t border-gray-100 bg-white p-4">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              title="Attach document to active knowledge base"
              className="flex h-11 w-11 items-center justify-center rounded-2xl border border-gray-200 text-gray-500 transition hover:border-orange-500 hover:text-orange-600 hover:bg-orange-50/50"
            >
              <Paperclip className="h-4 w-4" />
            </button>
            <textarea
              rows={1}
              value={inputQuery}
              onChange={(e) => setInputQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSendMessage();
                }
              }}
              placeholder={`Ask anything about ${activeKbName}...`}
              className="flex-1 resize-none rounded-2xl border border-gray-200 bg-gray-50/50 px-4 py-2.5 text-sm outline-none transition focus:border-orange-500 focus:bg-white focus:ring-4 focus:ring-orange-500/10 min-h-[44px] max-h-32"
            />
            <button
              type="submit"
              disabled={sending || !inputQuery.trim()}
              className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-r from-[#FF6A00] to-[#FF5100] text-white shadow-lg shadow-orange-500/20 transition hover:brightness-105 active:scale-95 disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
