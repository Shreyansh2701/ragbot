import React, { useEffect, useState, useRef } from 'react';
import { kbApi, uploadApi, widgetKeyApi, chatApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { KnowledgeBase, WidgetKey, WidgetKeyCreated, DocItem, ChatMessage } from '../types';
import { copyToClipboard } from '../utils/clipboard';
import { buildChatHistory } from '../utils/chatHistory';
import { ThemeToggle } from '../components/ThemeToggle';
import { BrandMark } from '../components/BrandMark';
import { useTheme } from '../context/ThemeContext';
import { useVoiceInput } from '../hooks/useVoiceInput';

import {
  Home,
  Plus,
  Trash2,
  Upload,
  Key,
  Copy,
  Check,
  FileText,
  Send,
  Bot,
  ChevronDown,
  LogOut,
  X,
  ShieldCheck,
  AlertCircle,
  FileSpreadsheet,
  FileCode,
  FolderOpen,
  Menu,
  Mic,
  Square,
} from 'lucide-react';

export const AdminPage: React.FC = () => {
  let user: { id: string; email: string } | null = null;
  let logout: () => void = () => {};
  try {
    const auth = useAuth();
    user = auth.user;
    logout = auth.logout;
  } catch {
    // Allows isolated testing without AuthProvider wrapper
  }

  // Knowledge bases state
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [selectedKb, setSelectedKb] = useState<KnowledgeBase | null>(null);
  const [loadingKbs, setLoadingKbs] = useState(true);
  const [newKbName, setNewKbName] = useState('');
  const [creatingKb, setCreatingKb] = useState(false);
  const [showNewKbModal, setShowNewKbModal] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Documents state
  const [documents, setDocuments] = useState<DocItem[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [deletingDoc, setDeletingDoc] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const docsAbortRef = useRef<AbortController | null>(null);
  const keysAbortRef = useRef<AbortController | null>(null);

  // Widget keys state
  const [widgetKeys, setWidgetKeys] = useState<WidgetKey[]>([]);
  const [showKeysModal, setShowKeysModal] = useState(false);
  const [newKeyLabel, setNewKeyLabel] = useState('');
  const [newKeyOrigins, setNewKeyOrigins] = useState('');
  const [createdRawKey, setCreatedRawKey] = useState<WidgetKeyCreated | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [activeSnippetTab, setActiveSnippetTab] = useState<'widget' | 'curl' | 'js'>('widget');
  const [snippetCopied, setSnippetCopied] = useState(false);

  // Chat state
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [inputQuery, setInputQuery] = useState('');
  const [sendingChat, setSendingChat] = useState(false);
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const voice = useVoiceInput({
    value: inputQuery,
    onChange: setInputQuery,
  });

  // Navigation state
  const [activeWorkspaceTab, setActiveWorkspaceTab] = useState<'home' | 'team'>('home');
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);
  const { theme } = useTheme();
  // Fetch Knowledge Bases
  const fetchKbs = async () => {
    try {
      setLoadingKbs(true);
      const res = await kbApi.list();
      setKbs(res.data);
      if (res.data.length > 0 && !selectedKb) {
        setSelectedKb(res.data[0]);
      } else if (selectedKb) {
        const stillExists = res.data.find((k) => k.id === selectedKb.id);
        setSelectedKb(stillExists || res.data[0] || null);
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to load knowledge bases.');
    } finally {
      setLoadingKbs(false);
    }
  };

  // Fetch Documents for selected KB
  const fetchDocuments = async (kbId: string) => {
    docsAbortRef.current?.abort();
    const controller = new AbortController();
    docsAbortRef.current = controller;
    setLoadingDocs(true);
    try {
      const res = await kbApi.listDocuments(kbId, controller.signal);
      if (docsAbortRef.current === controller) {
        setDocuments(res.data || []);
      }
    } catch (err: unknown) {
      const e = err as { name?: string; code?: string };
      if (e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED') return;
      if (docsAbortRef.current === controller) {
        setDocuments([]);
      }
    } finally {
      if (docsAbortRef.current === controller) {
        setLoadingDocs(false);
      }
    }
  };

  // Fetch Widget Keys
  const fetchWidgetKeys = async (kbId: string) => {
    keysAbortRef.current?.abort();
    const controller = new AbortController();
    keysAbortRef.current = controller;
    try {
      const res = await widgetKeyApi.list(kbId, controller.signal);
      if (keysAbortRef.current === controller) {
        setWidgetKeys(res.data);
      }
    } catch (err: unknown) {
      const e = err as { name?: string; code?: string };
      if (e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED') return;
      if (keysAbortRef.current === controller) {
        setWidgetKeys([]);
      }
    }
  };

  useEffect(() => {
    fetchKbs();
  }, []);

  useEffect(() => {
    setCreatedRawKey(null);
    if (selectedKb) {
      setDocuments([]);
      setWidgetKeys([]);
      fetchDocuments(selectedKb.id);
      fetchWidgetKeys(selectedKb.id);
      setChatMessages([
        {
          id: 'welcome',
          role: 'bot',
          content: `Hello! I'm ready to answer questions about your knowledge base "${selectedKb.display_name}". Ask anything grounded in your documents.`,
          timestamp: 'Just now',
        },
      ]);
      return () => {
        docsAbortRef.current?.abort();
        keysAbortRef.current?.abort();
      };
    } else {
      setDocuments([]);
      setWidgetKeys([]);
      setLoadingDocs(false);
    }
  }, [selectedKb?.id]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [chatMessages, sendingChat]);

  useEffect(() => {
    const el = chatInputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 112)}px`;
  }, [inputQuery]);

  // Create Knowledge Base
  const handleCreateKb = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKbName.trim()) return;
    setCreatingKb(true);
    setError(null);
    try {
      const res = await kbApi.create(newKbName.trim());
      setNewKbName('');
      setShowNewKbModal(false);
      await fetchKbs();
      setSelectedKb(res.data);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to create knowledge base.');
    } finally {
      setCreatingKb(false);
    }
  };

  // Delete Knowledge Base
  const handleDeleteKb = async (kbId: string, name: string) => {
    if (!confirm(`Are you sure you want to delete "${name}"? This action cannot be undone.`)) {
      return;
    }
    try {
      await kbApi.delete(kbId);
      if (selectedKb?.id === kbId) {
        setSelectedKb(null);
      }
      await fetchKbs();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to delete knowledge base.');
    }
  };

  // Delete Document / Chunks
  const handleDeleteDocument = async (filename: string) => {
    if (!selectedKb) return;
    if (!confirm(`Are you sure you want to delete "${filename}" and remove all its indexed chunks?`)) {
      return;
    }
    try {
      setDeletingDoc(filename);
      await kbApi.deleteDocument(selectedKb.id, filename);
      await fetchDocuments(selectedKb.id);
      await fetchKbs();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to delete document chunks.');
    } finally {
      setDeletingDoc(null);
    }
  };

  // File Upload
  const handleFileUpload = async (files: FileList | null) => {
    if (!files || files.length === 0 || !selectedKb) return;
    setError(null);

    const file = files[0];

    const MAX_MB = 100;
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`File is too large (${(file.size / (1024 * 1024)).toFixed(1)} MB). Maximum allowed size is ${MAX_MB} MB.`);
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    setUploading(true);
    const tempDoc: DocItem = {
      filename: file.name,
      status: 'Processing',
      added: 'Just now',
      size: `${(file.size / (1024 * 1024)).toFixed(1)} MB`,
    };
    setDocuments((prev) => [tempDoc, ...prev]);

    try {
      const res = await uploadApi.upload(file, selectedKb.id);
      setDocuments((prev) =>
        prev.map((d) =>
          d.filename === file.name
            ? { ...d, status: 'Indexed', chunks: res.data.chunks }
            : d
        )
      );

      setChatMessages((prev) => [
        ...prev,
        {
          id: String(Date.now()),
          role: 'bot',
          content: `Indexed ${res.data.file} (${res.data.chunks} chunks). You can now ask questions grounded in this document.`,
          timestamp: 'Just now',
        },
      ]);
      await fetchKbs();
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { status?: number; data?: { detail?: string } };
        message?: string;
      };
      const serverDetail = axiosErr.response?.data?.detail;
      const status = axiosErr.response?.status;
      let userMessage = 'Failed to upload document.';
      if (serverDetail) {
        userMessage = serverDetail;
      } else if (status === 413) {
        userMessage = 'File is too large. Maximum upload size is 100 MB.';
      } else if (status === 400) {
        userMessage = 'Unsupported file type or bad request.';
      } else if (status === 401) {
        userMessage = 'Session expired. Please log in again.';
      } else if (status === 500) {
        userMessage = 'Server error while processing the file. Check server logs.';
      } else if (axiosErr.message) {
        userMessage = axiosErr.message;
      }
      console.error('[Upload error]', { status, serverDetail, raw: err });
      setError(userMessage);
      setDocuments((prev) => prev.filter((d) => d.filename !== file.name));
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  // Chat query
  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputQuery.trim() || sendingChat) return;

    if (!selectedKb) {
      alert('Please create or select a knowledge base first.');
      return;
    }

    if (voice.isListening) {
      voice.stopListening({ abort: true });
    }
    voice.clearError();

    const queryText = inputQuery.trim();
    const history = buildChatHistory(chatMessages);

    setInputQuery('');

    const userMessage: ChatMessage = {
      id: String(Date.now()),
      role: 'user',
      content: queryText,
      timestamp: 'Just now',
    };
    setChatMessages((prev) => [...prev, userMessage]);
    setSendingChat(true);

    try {
      const res =
        history.length > 0
          ? await chatApi.send(queryText, selectedKb.id, undefined, history)
          : await chatApi.send(queryText, selectedKb.id);
      const botMessage: ChatMessage = {
        id: String(Date.now() + 1),
        role: 'bot',
        content: res.data.answer,
        sources: res.data.sources,
        timestamp: 'Just now',
      };
      setChatMessages((prev) => [...prev, botMessage]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setChatMessages((prev) => [
        ...prev,
        {
          id: String(Date.now() + 1),
          role: 'system',
          content: `Error: ${axiosErr.response?.data?.detail || 'Failed to get answer.'}`,
          timestamp: 'Just now',
        },
      ]);
    } finally {
      setSendingChat(false);
    }
  };

  // Create Widget Key
  const handleCreateWidgetKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedKb) return;

    try {
      const origins = newKeyOrigins
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await widgetKeyApi.create(
        selectedKb.id,
        newKeyLabel.trim() || undefined,
        origins.length > 0 ? origins : undefined
      );
      setCreatedRawKey(res.data);
      setNewKeyLabel('');
      setNewKeyOrigins('');
      await fetchWidgetKeys(selectedKb.id);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to create widget key.');
    }
  };

  // Revoke Widget Key
  const handleRevokeKey = async (keyId: string) => {
    if (!selectedKb || !confirm('Revoke this key immediately? External embeds using it will stop working.')) return;
    try {
      await widgetKeyApi.revoke(selectedKb.id, keyId);
      await fetchWidgetKeys(selectedKb.id);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || 'Failed to revoke key.');
    }
  };

  // Snippet Generation (Always uses scoped widget key, NEVER access tokens)
  const activeWidgetKey = widgetKeys.find((k) => !k.revoked_at) || widgetKeys[0];
  const displayWidgetKey = activeWidgetKey
    ? `wk_${activeWidgetKey.key_prefix}************************`
    : 'wk_generate_a_key_first';

  const widgetSnippet = `<!-- GlobalChatbot Embed Widget -->
<script
  src="${window.location.origin}/widget.js"
  data-api-key="${displayWidgetKey}"
  data-kb-id="${selectedKb?.id || 'YOUR_KB_ID'}"
  data-api-url="${window.location.origin}"
  data-title="${selectedKb?.display_name || 'AI Assistant'}"
  data-theme-color="#17171c"
  data-position="bottom-right"
></script>`;

  const curlSnippet = `curl -X POST "${window.location.origin}/chat" \\
  -H "X-API-Key: ${displayWidgetKey}" \\
  -H "Content-Type: application/json" \\
  -d '{
    "query": "What is the policy?",
    "kb_id": "${selectedKb?.id || 'YOUR_KB_ID'}"
  }'`;

  const jsSnippet = `const res = await fetch("${window.location.origin}/chat", {
  method: "POST",
  headers: {
    "X-API-Key": "${displayWidgetKey}",
    "Content-Type": "application/json"
  },
  body: JSON.stringify({
    query: "What is the policy?",
    kb_id: "${selectedKb?.id || 'YOUR_KB_ID'}"
  })
});
const data = await res.json();
console.log(data.answer);`;

  const getActiveSnippet = () => {
    switch (activeSnippetTab) {
      case 'widget':
        return widgetSnippet;
      case 'curl':
        return curlSnippet;
      case 'js':
        return jsSnippet;
    }
  };

  const handleCopySnippet = async (text: string) => {
    await copyToClipboard(text);
    setSnippetCopied(true);
    setTimeout(() => setSnippetCopied(false), 2000);
  };

  const handleCopyRawKey = async (key: string) => {
    await copyToClipboard(key);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2000);
  };

  const getFileIcon = (filename: string) => {
    const ext = filename.split('.').pop()?.toLowerCase();
    if (ext === 'pdf') return <FileText className="w-4 h-4 text-[#b30000] dark:text-[#ffad9b]" />;
    if (ext === 'csv') return <FileSpreadsheet className="w-4 h-4 text-[#003c33] dark:text-[#edfce9]" />;
    if (ext === 'json') return <FileCode className="w-4 h-4 text-[#1863dc] dark:text-[#9dc0f6]" />;
    if (ext === 'md' || ext === 'txt') return <FileCode className="w-4 h-4 text-[#17171c] dark:text-white" />;
    return <FileText className="w-4 h-4 text-[#616161] dark:text-[#93939f]" />;
  };

  return (
    <div className="flex flex-col lg:flex-row h-screen h-[100dvh] w-full overflow-hidden bg-white dark:bg-[#17171c] text-[#212121] dark:text-[#f2f2f2] font-sans relative transition-colors">
      {/* Mobile Sidebar Overlay Backdrop */}
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40 dark:bg-black/65 backdrop-blur-[1px] lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 1. LEFT SIDEBAR (Soft Stone / Dark Near-Black Rail)               */}
      {/* ================================================================= */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 lg:w-64 flex-shrink-0 bg-[#eeece7] dark:bg-[#111115] border-r border-[#d9d9dd] dark:border-[#2c2c35] flex flex-col justify-between transition-transform duration-300 ease-in-out lg:static lg:translate-x-0 ${
          mobileSidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex flex-col min-h-0 flex-1">
          {/* Brand Header */}
          <div className="flex items-center justify-between px-4 py-4 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
            <div className="flex items-center gap-2.5 min-w-0">
              <BrandMark className="w-6 h-6 flex-shrink-0" inverted={theme === 'dark'} />
              <span className="font-display text-base font-normal tracking-[-0.02em] text-[#17171c] dark:text-white truncate">
                GlobalChatbot
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <ThemeToggle compact />
              <button
                onClick={() => setMobileSidebarOpen(false)}
                className="p-1 rounded-[4px] text-[#616161] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white hover:bg-black/5 dark:hover:bg-white/10 transition-colors lg:hidden"
                aria-label="Close navigation"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Operator Profile Card */}
          <div className="px-3 py-2.5 mx-3 mt-3 rounded-[8px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] flex items-center justify-between">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-full bg-[#003c33] flex items-center justify-center font-medium text-white text-xs flex-shrink-0">
                {user?.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </div>
              <div className="min-w-0">
                <p className="text-xs font-medium text-[#17171c] dark:text-white truncate">
                  {user?.email ? user.email.split('@')[0] : 'Operator'}
                </p>
                <p className="text-[11px] text-[#616161] dark:text-[#93939f] truncate">
                  {user?.email || 'admin@example.com'}
                </p>
              </div>
            </div>
          </div>

          {/* WORKSPACE SECTION */}
          <div className="px-3 mt-5">
            <p className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f] px-2.5 mb-2">
              Workspace
            </p>
            <button
              onClick={() => setActiveWorkspaceTab('home')}
              className={`w-full flex items-center gap-2.5 px-3.5 py-2 rounded-[32px] text-xs font-medium transition-colors ${
                activeWorkspaceTab === 'home'
                  ? 'bg-[#17171c] text-white dark:bg-white dark:text-[#17171c]'
                  : 'text-[#212121] dark:text-[#d9d9dd] hover:bg-black/5 dark:hover:bg-white/10'
              }`}
            >
              <Home className="w-3.5 h-3.5" />
              <span>Knowledge Bases</span>
            </button>
          </div>

          {/* KNOWLEDGE BASES SECTION */}
          <div className="px-3 mt-6 flex-1 min-h-0 overflow-y-auto pb-4">
            <div className="flex items-center justify-between px-2.5 mb-2">
              <span className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f]">
                Projects
              </span>
              <button
                onClick={() => setShowNewKbModal(true)}
                className="flex items-center justify-center w-6 h-6 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] text-[#17171c] dark:text-white hover:border-[#17171c] dark:hover:border-white/50 transition-colors"
                title="Create Knowledge Base"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>

            {loadingKbs ? (
              <div className="px-2.5 py-2 text-xs text-[#616161] dark:text-[#93939f]">Loading...</div>
            ) : kbs.length === 0 ? (
              <div className="px-2.5 py-3 text-xs text-[#616161] dark:text-[#93939f]">
                No KBs created yet. Click + to add one.
              </div>
            ) : (
              <div className="space-y-1.5">
                {kbs.map((kb) => {
                  const isSelected = selectedKb?.id === kb.id;
                  return (
                    <div key={kb.id} className="group">
                      <button
                        onClick={() => {
                          setSelectedKb(kb);
                          setMobileSidebarOpen(false);
                        }}
                        className={`w-full flex items-center justify-between px-3 py-2 rounded-[8px] text-xs font-medium transition-colors ${
                          isSelected
                            ? 'bg-white dark:bg-[#1e1e26] text-[#17171c] dark:text-white border border-[#17171c] dark:border-white/40'
                            : 'text-[#212121] dark:text-[#d9d9dd] border border-transparent hover:bg-white/60 dark:hover:bg-white/5'
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`w-2 h-2 rounded-full flex-shrink-0 ${
                              isSelected ? 'bg-[#ff7759]' : 'bg-[#93939f]'
                            }`}
                          />
                          <FolderOpen className="w-3.5 h-3.5 flex-shrink-0 text-[#003c33] dark:text-[#edfce9]" />
                          <span className="truncate">{kb.display_name}</span>
                        </div>
                        <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity">
                          <span
                            role="button"
                            tabIndex={0}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteKb(kb.id, kb.display_name);
                            }}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' || e.key === ' ') {
                                e.stopPropagation();
                                handleDeleteKb(kb.id, kb.display_name);
                              }
                            }}
                            className="p-1 text-[#616161] dark:text-[#93939f] hover:text-[#b30000] dark:hover:text-[#ffad9b] transition-colors"
                            title="Delete"
                          >
                            <Trash2 className="w-3 h-3" />
                          </span>
                        </div>
                      </button>

                      {isSelected && (
                        <div className="pl-3 pr-1 py-1.5 ml-3 border-l border-[#d9d9dd] dark:border-[#2c2c35] mt-1 space-y-1 text-[11px] text-[#616161] dark:text-[#93939f]">
                          <div className="flex items-center justify-between px-2 py-0.5">
                            <span>Indexed vectors</span>
                            <span className="font-mono text-[11px] tabular-nums text-[#17171c] dark:text-white">
                              {kb.vectors_count} chunks
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              setShowKeysModal(true);
                              setMobileSidebarOpen(false);
                            }}
                            className="w-full flex items-center justify-between px-2 py-1.5 rounded-[6px] text-[#17171c] dark:text-[#f2f2f2] hover:bg-white dark:hover:bg-white/10 transition-colors"
                          >
                            <span className="flex items-center gap-1.5 font-medium">
                              <Key className="w-3 h-3 text-[#003c33] dark:text-[#edfce9]" />
                              <span>Widget Keys</span>
                            </span>
                            <span className="font-mono text-[10px] tabular-nums px-1.5 py-0.5 rounded-[30px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] text-[#616161] dark:text-[#d9d9dd]">
                              {widgetKeys.filter((k) => !k.revoked_at).length}
                            </span>
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Sidebar Footer */}
        <div className="p-3 border-t border-[#d9d9dd] dark:border-[#2c2c35]">
          <button
            onClick={logout}
            className="w-full flex items-center gap-2.5 px-3.5 py-2 rounded-[32px] text-xs font-medium text-[#616161] dark:text-[#93939f] hover:text-[#b30000] dark:hover:text-[#ffad9b] hover:bg-[#fff5f5] dark:hover:bg-[#b30000]/15 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Log out</span>
          </button>
        </div>
      </aside>

      {/* ================================================================= */}
      {/* 2. MIDDLE PANEL: UPLOAD & KNOWLEDGE BASE                          */}
      {/* ================================================================= */}
      <section className="flex-1 flex flex-col min-w-0 bg-white dark:bg-[#17171c] border-r border-[#d9d9dd] dark:border-[#2c2c35] p-5 sm:p-8 overflow-y-auto transition-colors">
        {/* Mobile Top Navigation Bar */}
        <div className="lg:hidden flex items-center justify-between pb-4 mb-5 border-b border-[#d9d9dd] dark:border-[#2c2c35] -mx-5 px-5 sm:-mx-8 sm:px-8">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setMobileSidebarOpen(true)}
              className="p-1.5 rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35] text-[#17171c] dark:text-white hover:bg-[#eeece7] dark:hover:bg-white/10 transition-colors flex-shrink-0"
              title="Open Navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 min-w-0">
              <BrandMark className="w-5 h-5 flex-shrink-0" inverted={theme === 'dark'} />
              <span className="text-sm font-medium text-[#17171c] dark:text-white truncate max-w-[140px] sm:max-w-[220px]">
                {selectedKb?.display_name || 'Knowledge Base'}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-shrink-0">
            <ThemeToggle compact />
            {selectedKb && (
              <button
                onClick={() => setShowKeysModal(true)}
                className="p-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-[#17171c] dark:text-white hover:border-[#17171c] dark:hover:border-white/50 transition-colors"
                title={`Widget Keys for ${selectedKb.display_name}`}
              >
                <Key className="w-3.5 h-3.5" />
              </button>
            )}
            <button
              onClick={() => setMobileChatOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium hover:bg-[#003c33] dark:hover:bg-[#edfce9] transition-colors"
              title="Open AI Chat"
            >
              <Bot className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">AI Chat</span>
            </button>
          </div>
        </div>

        {/* Error banner */}
        {error && (
          <div
            role="alert"
            className="mb-5 p-3.5 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000] dark:border-[#ff7759]/50 text-[#b30000] dark:text-[#ffad9b] text-xs flex items-center justify-between"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
            <button
              onClick={() => setError(null)}
              className="text-[#b30000] dark:text-[#ffad9b] hover:text-[#17171c] dark:hover:text-white transition-colors"
              aria-label="Dismiss error"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Breadcrumbs & Tablet/Mobile Console Toggle */}
        <div className="flex items-center justify-between gap-3 mb-3">
          <div className="flex items-center gap-2 font-mono text-[12px] text-[#616161] dark:text-[#93939f] min-w-0 truncate">
            <span>Home</span>
            <span aria-hidden="true">/</span>
            <span className="text-[#212121] dark:text-[#d9d9dd] truncate">Knowledge Base</span>
            {selectedKb && (
              <>
                <span aria-hidden="true">/</span>
                <span className="text-[#1863dc] dark:text-[#edfce9] truncate">{selectedKb.display_name}</span>
              </>
            )}
          </div>

          <button
            onClick={() => setMobileChatOpen(true)}
            className="xl:hidden flex items-center gap-1.5 px-3.5 py-1.5 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] hover:bg-[#003c33] dark:hover:bg-[#edfce9] text-xs font-medium transition-colors flex-shrink-0"
            title="Open AI Chat"
          >
            <Bot className="w-3.5 h-3.5" />
            <span>AI Chat</span>
          </button>
        </div>

        {/* Page Heading */}
        <div className="flex flex-wrap items-baseline justify-between gap-3 mb-6">
          <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white leading-[1.15] tracking-[-0.02em]">
            Upload Knowledge
          </h1>
          {selectedKb && (
            <span className="inline-flex items-center gap-2 rounded-[30px] border border-[#003c33]/20 dark:border-white/15 bg-[#edfce9] dark:bg-[#003c33] px-3 py-1 font-mono text-[11px] tabular-nums text-[#003c33] dark:text-[#edfce9]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#003c33] dark:bg-[#edfce9]" />
              <span>{selectedKb.vectors_count} vectors indexed</span>
            </span>
          )}
        </div>

        {/* Drag and drop upload zone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            handleFileUpload(e.dataTransfer.files);
          }}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          className={`relative border border-dashed rounded-[16px] p-8 text-center cursor-pointer transition-colors duration-200 mb-8 ${
            isDragging
              ? 'border-[#003c33] dark:border-[#edfce9] bg-[#edfce9] dark:bg-[#003c33]/40'
              : 'border-[#75758a] dark:border-[#3e3e4a] bg-[#eeece7]/45 dark:bg-[#1e1e26]/60 hover:bg-[#eeece7]/80 dark:hover:bg-[#1e1e26] hover:border-[#17171c] dark:hover:border-white/40'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            accept=".pdf,.txt,.md,.docx,.csv,.json"
            onChange={(e) => handleFileUpload(e.target.files)}
          />

          <div className="w-11 h-11 rounded-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] flex items-center justify-center mx-auto mb-3 text-[#17171c] dark:text-white">
            <Upload className="w-4 h-4" />
          </div>

          <p className="text-sm font-medium text-[#17171c] dark:text-white mb-1">
            {uploading ? 'Uploading and indexing document...' : 'Click to upload or drag and drop'}
          </p>
          <p className="text-xs text-[#616161] dark:text-[#93939f]">
            PDF, TXT, MD, DOCX, CSV or JSON (max. 100 MB)
          </p>

          {uploading && (
            <div className="w-48 h-1 bg-[#d9d9dd] dark:bg-[#2c2c35] rounded-full mx-auto mt-4 overflow-hidden">
              <div className="w-full h-full bg-[#003c33] dark:bg-[#edfce9] animate-pulse" />
            </div>
          )}
        </div>

        <div className="rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] flex flex-col">
          <div className="overflow-x-auto">
            <div className="min-w-[520px]">
              <div className="grid grid-cols-12 px-4 py-3 font-mono text-[11px] uppercase tracking-[0.03em] text-[#616161] dark:text-[#93939f] border-b border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7]/50 dark:bg-[#222229] sticky top-0 z-10">
                <div className="col-span-5 flex items-center gap-2">
                  <span>File Name</span>
                  {documents.length > 0 && (
                    <span className="px-2 py-0.5 bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] text-[#17171c] dark:text-white rounded-[30px] text-[10px] tabular-nums">
                      {documents.length}
                    </span>
                  )}
                </div>
                <div className="col-span-2 text-center">Status</div>
                <div className="col-span-2 text-center">Added</div>
                <div className="col-span-2 text-right">Size</div>
                <div className="col-span-1 text-center">Action</div>
              </div>

              <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] max-h-64 sm:max-h-72 overflow-y-auto">
                {loadingDocs ? (
                  <div className="p-8 text-center text-sm text-[#616161] dark:text-[#93939f] animate-pulse">
                    Loading documents...
                  </div>
                ) : documents.length === 0 ? (
                  <div className="p-8 text-center text-sm text-[#616161] dark:text-[#93939f]">
                    No documents uploaded yet. Drag and drop a file above to index chunks into this knowledge base.
                  </div>
                ) : (
                  documents.map((doc, idx) => (
                    <div
                      key={`${doc.filename}-${idx}`}
                      className="grid grid-cols-12 px-4 py-3.5 items-center hover:bg-[#eeece7]/35 dark:hover:bg-white/5 transition-colors text-xs"
                    >
                      <div className="col-span-5 flex items-center gap-3 min-w-0">
                        <div className="p-2 rounded-[4px] bg-[#eeece7] dark:bg-[#111115] border border-[#e5e7eb] dark:border-[#2c2c35] flex-shrink-0">
                          {getFileIcon(doc.filename)}
                        </div>
                        <div className="flex flex-col min-w-0">
                          <span className="font-medium text-[#17171c] dark:text-white truncate" title={doc.filename}>
                            {doc.filename}
                          </span>
                          {doc.chunks !== undefined && (
                            <span className="text-[11px] text-[#616161] dark:text-[#93939f] tabular-nums">
                              {doc.chunks} {doc.chunks === 1 ? 'chunk' : 'chunks'} indexed
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="col-span-2 text-center">
                        <span
                          className={`inline-block px-2.5 py-0.5 rounded-[30px] text-[11px] font-medium ${
                            doc.status === 'Indexed'
                              ? 'bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border border-[#003c33]/20 dark:border-white/15'
                              : 'bg-[#ffad9b]/30 dark:bg-[#ff7759]/20 text-[#17171c] dark:text-[#ffad9b] border border-[#ff7759]'
                          }`}
                        >
                          {doc.status}
                        </span>
                      </div>
                      <div className="col-span-2 text-center text-[#616161] dark:text-[#93939f]">{doc.added}</div>
                      <div className="col-span-2 text-right text-[#212121] dark:text-[#d9d9dd] font-mono text-[11px] tabular-nums">
                        {doc.size}
                      </div>
                      <div className="col-span-1 text-center">
                        <button
                          onClick={() => handleDeleteDocument(doc.filename)}
                          disabled={deletingDoc === doc.filename}
                          className="p-1.5 rounded-[4px] text-[#616161] dark:text-[#93939f] hover:text-[#b30000] dark:hover:text-[#ffad9b] hover:bg-[#fff5f5] dark:hover:bg-[#b30000]/15 transition-colors disabled:opacity-50 inline-flex items-center justify-center"
                          title={`Delete ${doc.filename} and remove chunks`}
                        >
                          {deletingDoc === doc.filename ? (
                            <span className="w-3.5 h-3.5 border-2 border-[#616161] dark:border-[#93939f] border-t-transparent rounded-full animate-spin" />
                          ) : (
                            <Trash2 className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Embedded Snippet & Scoped Widget Key */}
        <div className="mt-8 pt-6 border-t border-[#d9d9dd] dark:border-[#2c2c35]">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
            <div className="flex items-center gap-2.5 flex-wrap">
              <ShieldCheck className="w-4 h-4 text-[#003c33] dark:text-[#edfce9] flex-shrink-0" />
              <h2 className="font-mono text-xs uppercase tracking-[0.03em] text-[#17171c] dark:text-white">
                Embed &amp; Scoped Widget Key
              </h2>
              {selectedKb && (
                <button
                  type="button"
                  onClick={() => setShowKeysModal(true)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7] dark:bg-[#1b1b22] hover:border-[#17171c] dark:hover:border-white/50 text-[11px] font-medium text-[#17171c] dark:text-white transition-colors"
                >
                  <Key className="w-3 h-3 text-[#003c33] dark:text-[#edfce9]" />
                  <span>Manage Keys</span>
                </button>
              )}
            </div>
            <div className="flex items-center gap-1.5 self-start sm:self-auto overflow-x-auto max-w-full">
              <button
                onClick={() => setActiveSnippetTab('widget')}
                className={`px-3 py-1 rounded-[30px] border text-xs font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'widget'
                    ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                    : 'bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35] hover:border-[#17171c] dark:hover:border-white/50'
                }`}
              >
                HTML Widget
              </button>
              <button
                onClick={() => setActiveSnippetTab('curl')}
                className={`px-3 py-1 rounded-[30px] border text-xs font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'curl'
                    ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                    : 'bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35] hover:border-[#17171c] dark:hover:border-white/50'
                }`}
              >
                cURL
              </button>
              <button
                onClick={() => setActiveSnippetTab('js')}
                className={`px-3 py-1 rounded-[30px] border text-xs font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'js'
                    ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                    : 'bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35] hover:border-[#17171c] dark:hover:border-white/50'
                }`}
              >
                JavaScript
              </button>
            </div>
          </div>

          <div className="relative rounded-[8px] bg-[#071829] border border-[#071829] dark:border-[#2c2c35] p-4 overflow-hidden">
            <button
              onClick={() => handleCopySnippet(getActiveSnippet())}
              className="absolute top-3 right-3 flex items-center gap-1.5 px-3 py-1 rounded-[30px] bg-white/10 hover:bg-white/20 text-white text-[11px] font-medium transition-colors z-10"
              title="Copy snippet"
            >
              {snippetCopied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-[#edfce9]" />
                  <span className="text-[#edfce9]">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>Copy</span>
                </>
              )}
            </button>
            <pre className="font-mono text-xs text-[#edfce9] overflow-x-auto whitespace-pre pr-24 leading-relaxed">
              {getActiveSnippet()}
            </pre>
          </div>
        </div>
      </section>

      {/* Mobile Chat Overlay Backdrop */}
      {mobileChatOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[1px] xl:hidden"
          onClick={() => setMobileChatOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 3. RIGHT PANEL: AGENT CONSOLE (Near-Black + Deep Green Header)    */}
      {/* ================================================================= */}
      <section
        className={`fixed inset-y-0 right-0 z-50 w-full sm:w-96 xl:w-[400px] flex-shrink-0 bg-[#17171c] dark:bg-[#111115] text-white flex flex-col justify-between border-l border-[#17171c] dark:border-[#2c2c35] transition-transform duration-300 ease-in-out xl:static xl:translate-x-0 ${
          mobileChatOpen ? 'translate-x-0' : 'translate-x-full xl:translate-x-0'
        }`}
      >
        {/* Console Header (Deep Enterprise Green) */}
        <div className="px-4 py-3.5 bg-[#003c33] border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-[8px] bg-white/15 border border-white/15 flex items-center justify-center text-[#edfce9]">
              <Bot className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-medium text-white">AI Assistant</h2>
              <div className="flex items-center gap-1.5 text-[11px] text-[#edfce9]">
                <span className="w-1.5 h-1.5 rounded-full bg-[#edfce9]" />
                <span>RAG Active</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() =>
                setChatMessages([
                  {
                    id: String(Date.now()),
                    role: 'bot',
                    content: 'Chat refreshed. How can I help you with your documents?',
                    timestamp: 'Just now',
                  },
                ])
              }
              className="w-7 h-7 rounded-full bg-white/10 hover:bg-white/20 flex items-center justify-center text-white transition-colors"
              title="New Chat"
            >
              <Plus className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setMobileChatOpen(false)}
              className="xl:hidden w-7 h-7 rounded-full bg-white/10 hover:bg-white/20 flex items-center justify-center text-white transition-colors"
              title="Close Chat"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Message Feed */}
        <div className="flex-1 p-4 overflow-y-auto space-y-4 console-scroll">
          {chatMessages.map((msg) => {
            if (msg.role === 'user') {
              return (
                <div key={msg.id} className="flex flex-col items-end">
                  <div className="flex items-start gap-2 max-w-[86%]">
                    <div className="bg-[#003c33] border border-white/15 text-white px-3.5 py-2.5 rounded-[16px] rounded-tr-[4px] text-xs leading-relaxed break-words">
                      {msg.content}
                    </div>
                    <div className="w-6 h-6 rounded-full bg-white/10 border border-white/15 flex items-center justify-center text-white text-[10px] font-medium flex-shrink-0 mt-0.5">
                      {user?.email ? user.email.charAt(0).toUpperCase() : 'U'}
                    </div>
                  </div>
                  <span className="text-[10px] text-[#93939f] mt-1 mr-8">{msg.timestamp}</span>
                </div>
              );
            }

            if (msg.role === 'system') {
              return (
                <div key={msg.id} className="flex justify-center">
                  <div className="max-w-[90%] rounded-[8px] border border-[#ff7759]/50 bg-[#ff7759]/10 px-3 py-2 text-xs text-[#ffad9b] text-center">
                    {msg.content}
                  </div>
                </div>
              );
            }

            return (
              <div key={msg.id} className="flex flex-col items-start">
                <div className="flex items-start gap-2.5 max-w-[92%]">
                  <div className="w-6 h-6 rounded-[6px] bg-[#003c33] border border-white/15 flex items-center justify-center text-[#edfce9] flex-shrink-0 mt-0.5">
                    <Bot className="w-3.5 h-3.5" />
                  </div>
                  <div className="bg-[#222229] border border-white/10 p-3.5 rounded-[16px] rounded-tl-[4px] text-xs text-[#f2f2f2] leading-relaxed space-y-2.5">
                    <div className="whitespace-pre-wrap">{msg.content}</div>

                    {msg.sources && msg.sources.length > 0 && (
                      <div className="pt-2.5 border-t border-white/10">
                        <button
                          onClick={() =>
                            setExpandedSources((prev) => ({
                              ...prev,
                              [msg.id]: !prev[msg.id],
                            }))
                          }
                          className="text-[11px] text-[#ffad9b] hover:text-[#ff7759] flex items-center gap-1 font-medium transition-colors"
                        >
                          <span>{msg.sources.length} Sources cited</span>
                          <ChevronDown
                            className={`w-3 h-3 transition-transform ${
                              expandedSources[msg.id] ? 'rotate-180' : ''
                            }`}
                          />
                        </button>

                        {expandedSources[msg.id] && (
                          <div className="mt-2 space-y-1.5">
                            {msg.sources.map((src, idx) => (
                              <div
                                key={idx}
                                className="flex items-center justify-between gap-2 p-2 rounded-[4px] bg-[#111115] border border-white/10 text-[11px]"
                              >
                                <span className="text-white font-medium truncate">
                                  {src.file}
                                </span>
                                <span className="font-mono text-[10px] tabular-nums px-1.5 py-0.5 rounded-[4px] bg-[#ff7759]/15 text-[#ffad9b] border border-[#ff7759]/30 flex-shrink-0">
                                  {Math.round(src.relevance_score * 100)}%
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
                <span className="text-[10px] text-[#93939f] mt-1 ml-9">{msg.timestamp}</span>
              </div>
            );
          })}

          {sendingChat && (
            <div className="flex items-center gap-2 text-xs text-[#edfce9] pl-8">
              <span className="w-2 h-2 rounded-full bg-[#ff7759] animate-ping" />
              <span>Retrieving grounded context...</span>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Bottom Input Area */}
        <div className="p-4 border-t border-white/10 bg-[#17171c] dark:bg-[#111115]">
          {(voice.isListening || voice.error) && (
            <div
              role="status"
              aria-live="polite"
              className={`mb-2.5 flex items-center gap-2 rounded-[8px] px-3 py-1.5 text-[11px] ${
                voice.error
                  ? 'border border-[#ff7759]/50 bg-[#ff7759]/10 text-[#ffad9b]'
                  : 'border border-[#003c33] bg-[#003c33]/40 text-[#edfce9]'
              }`}
            >
              {voice.isListening && (
                <span className="h-2 w-2 rounded-full bg-[#ff7759] animate-pulse flex-shrink-0" />
              )}
              <span>{voice.error || 'Listening... Speak your question'}</span>
            </div>
          )}
          <form onSubmit={handleSendMessage} className="flex items-end gap-2">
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
              placeholder="Ask a question about your documents..."
              className="flex-1 resize-none bg-[#222229] border border-white/15 focus:border-[#9b60aa] rounded-[20px] py-2.5 px-4 text-xs text-white placeholder-[#93939f] focus:outline-none transition-colors min-h-[38px] max-h-28 overflow-y-auto leading-relaxed"
            />
            <button
              type="button"
              onClick={voice.toggleListening}
              disabled={sendingChat}
              aria-label={voice.isListening ? 'Stop voice input' : 'Start voice input'}
              aria-pressed={voice.isListening}
              title={
                voice.isListening
                  ? 'Stop listening'
                  : voice.isSupported
                  ? 'Speak your question'
                  : 'Voice input is not supported in this browser'
              }
              className={`w-9 h-9 rounded-full flex items-center justify-center flex-shrink-0 transition-colors disabled:opacity-40 ${
                voice.isListening
                  ? 'bg-[#ff7759] text-white ring-2 ring-[#ff7759]/40 animate-pulse'
                  : 'bg-[#222229] border border-white/15 text-[#93939f] hover:text-white hover:border-white/40'
              } ${!voice.isSupported ? 'opacity-60' : ''}`}
            >
              {voice.isListening ? (
                <Square className="w-3.5 h-3.5 fill-current" />
              ) : (
                <Mic className="w-3.5 h-3.5" />
              )}
            </button>
            <button
              type="submit"
              disabled={!inputQuery.trim() || sendingChat}
              className="w-9 h-9 rounded-full bg-white hover:bg-[#edfce9] disabled:opacity-40 text-[#17171c] flex items-center justify-center flex-shrink-0 transition-colors"
              aria-label="Send query"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          </form>
          <p className="text-[10px] text-[#93939f] text-center mt-2">
            Answers are grounded in indexed documents. Verify critical details.
          </p>
        </div>
      </section>

      {/* ================================================================= */}
      {/* 4. MODALS: ADD KNOWLEDGE BASE                                     */}
      {/* ================================================================= */}
      {showNewKbModal && (
        <div className="fixed inset-0 z-50 bg-black/50 dark:bg-black/70 backdrop-blur-[1px] flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 sm:p-7 shadow-[0_24px_48px_rgba(0,0,0,0.18)]">
            <div className="flex items-center justify-between mb-5">
              <h2 className="font-display text-2xl font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                Create Knowledge Base
              </h2>
              <button
                onClick={() => setShowNewKbModal(false)}
                className="p-1 rounded-full text-[#616161] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7] dark:hover:bg-white/10 transition-colors"
                aria-label="Close modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateKb} className="space-y-4">
              <div>
                <label className="block font-mono text-[11px] uppercase tracking-[0.03em] text-[#212121] dark:text-[#d9d9dd] mb-1.5">
                  Knowledge Base Name
                </label>
                <input
                  type="text"
                  value={newKbName}
                  onChange={(e) => setNewKbName(e.target.value)}
                  placeholder="e.g. Support Documentation"
                  required
                  className="w-full bg-white dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35] focus:border-[#9b60aa] rounded-[4px] px-3.5 py-2.5 text-sm text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] focus:outline-none"
                />
                <p className="text-[11px] text-[#616161] dark:text-[#93939f] mt-1.5">
                  Letters, numbers, underscores, dashes, and spaces only (max 64 chars).
                </p>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setShowNewKbModal(false)}
                  className="px-4 py-2 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] text-xs font-medium text-[#212121] dark:text-[#d9d9dd] hover:border-[#17171c] dark:hover:border-white/50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingKb || !newKbName.trim()}
                  className="px-5 py-2 rounded-[32px] text-xs font-medium bg-[#17171c] dark:bg-white hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-40 text-white dark:text-[#17171c] transition-colors"
                >
                  {creatingKb ? 'Creating...' : 'Create Knowledge Base'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ================================================================= */}
      {/* 5. MODALS: WIDGET KEYS & SETTINGS                                 */}
      {/* ================================================================= */}
      {showKeysModal && (
        <div className="fixed inset-0 z-50 bg-black/50 dark:bg-black/70 backdrop-blur-[1px] flex items-center justify-center p-4">
          <div className="w-full max-w-2xl bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] rounded-[22px] p-6 sm:p-7 shadow-[0_24px_48px_rgba(0,0,0,0.18)] max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-5 pb-3.5 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
              <div className="flex items-center gap-2.5 min-w-0">
                <Key className="w-5 h-5 text-[#003c33] dark:text-[#edfce9] flex-shrink-0" />
                <div className="min-w-0">
                  <h2 className="font-display text-2xl font-normal tracking-[-0.01em] text-[#17171c] dark:text-white">
                    Widget Keys &amp; Permissions
                  </h2>
                  {selectedKb && (
                    <p className="text-xs text-[#616161] dark:text-[#93939f] truncate">
                      Project: <span className="font-medium text-[#17171c] dark:text-white">{selectedKb.display_name}</span>
                    </p>
                  )}
                </div>
              </div>
              <button
                onClick={() => setShowKeysModal(false)}
                className="p-1 rounded-full text-[#616161] dark:text-[#93939f] hover:text-[#17171c] dark:hover:text-white hover:bg-[#eeece7] dark:hover:bg-white/10 transition-colors"
                aria-label="Close modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Created Key Banner */}
            {createdRawKey && (
              <div className="mb-5 p-4 rounded-[8px] bg-[#edfce9] dark:bg-[#003c33] border border-[#003c33]/25 dark:border-white/15 text-xs space-y-2.5">
                <p className="font-medium text-[#003c33] dark:text-[#edfce9] flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4" />
                  <span>Key Generated Successfully</span>
                </p>
                <p className="text-[#212121] dark:text-white/90">
                  Copy this key now. For your security, it will not be displayed again:
                </p>
                <div className="flex items-center justify-between gap-2 bg-[#071829] px-3 py-2.5 rounded-[4px] font-mono text-[#edfce9]">
                  <span className="truncate">{createdRawKey.raw_key}</span>
                  <button
                    onClick={() => handleCopyRawKey(createdRawKey.raw_key)}
                    className="text-white/80 hover:text-white transition-colors flex-shrink-0"
                    title="Copy key"
                  >
                    {copiedKey ? <Check className="w-4 h-4 text-[#edfce9]" /> : <Copy className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            )}

            {/* Create new key form */}
            <form onSubmit={handleCreateWidgetKey} className="space-y-4 mb-6 p-4 rounded-[8px] bg-[#eeece7] dark:bg-[#111115] border border-[#d9d9dd] dark:border-[#2c2c35]">
              <h3 className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#17171c] dark:text-white">
                Generate New Widget Key
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                    Key Label
                  </label>
                  <input
                    type="text"
                    value={newKeyLabel}
                    onChange={(e) => setNewKeyLabel(e.target.value)}
                    placeholder="e.g. Website Widget"
                    className="w-full bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] focus:border-[#9b60aa] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-[#212121] dark:text-[#d9d9dd] mb-1">
                    Allowed Origins (optional)
                  </label>
                  <input
                    type="text"
                    value={newKeyOrigins}
                    onChange={(e) => setNewKeyOrigins(e.target.value)}
                    placeholder="https://example.com"
                    className="w-full bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] focus:border-[#9b60aa] rounded-[4px] px-3 py-2 text-xs text-[#212121] dark:text-white placeholder-[#616161] dark:placeholder-[#93939f] focus:outline-none"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={!selectedKb}
                className="px-4 py-2 rounded-[32px] text-xs font-medium bg-[#17171c] dark:bg-white hover:bg-[#003c33] dark:hover:bg-[#edfce9] disabled:opacity-40 text-white dark:text-[#17171c] transition-colors"
              >
                Create Key for {selectedKb?.display_name || 'KB'}
              </button>
            </form>

            {/* Keys Table */}
            <div>
              <h3 className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#616161] dark:text-[#93939f] mb-2.5">
                Existing Keys
              </h3>
              <div className="divide-y divide-[#e5e7eb] dark:divide-[#2c2c35] rounded-[8px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#111115]">
                {widgetKeys.length === 0 ? (
                  <p className="p-4 text-xs text-[#616161] dark:text-[#93939f]">No keys generated for this KB yet.</p>
                ) : (
                  widgetKeys.map((k) => (
                    <div
                      key={k.id}
                      className="flex items-center justify-between p-3.5 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[#17171c] dark:text-white font-medium">
                            wk_{k.key_prefix}...
                          </span>
                          {k.label && <span className="text-[#212121] dark:text-[#d9d9dd]">({k.label})</span>}
                          {k.revoked_at ? (
                            <span className="px-2 py-0.5 rounded-[30px] text-[10px] font-medium bg-[#fff5f5] dark:bg-[#b30000]/20 text-[#b30000] dark:text-[#ffad9b] border border-[#b30000]/30 dark:border-[#ff7759]/40">
                              Revoked
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-[30px] text-[10px] font-medium bg-[#edfce9] dark:bg-[#003c33] text-[#003c33] dark:text-[#edfce9] border border-[#003c33]/20 dark:border-white/15">
                              Active
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-[#616161] dark:text-[#93939f] mt-0.5">
                          Created {new Date(k.created_at).toLocaleDateString()} · Chat-Only
                        </p>
                      </div>

                      {!k.revoked_at && (
                        <button
                          onClick={() => handleRevokeKey(k.id)}
                          className="px-3 py-1 rounded-[30px] border border-[#b30000]/30 dark:border-[#ff7759]/40 text-[#b30000] dark:text-[#ffad9b] hover:bg-[#fff5f5] dark:hover:bg-[#b30000]/20 text-xs font-medium transition-colors"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
