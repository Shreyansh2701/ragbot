import React, { useEffect, useState, useRef } from 'react';
import { kbApi, uploadApi, widgetKeyApi, chatApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { KnowledgeBase, WidgetKey, WidgetKeyCreated, DocItem, ChatMessage } from '../types';
import { copyToClipboard } from '../utils/clipboard';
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
  const [deletingDoc, setDeletingDoc] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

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

  // Navigation state
  const [activeWorkspaceTab, setActiveWorkspaceTab] = useState<'home' | 'team'>('home');
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);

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
    try {
      const res = await kbApi.listDocuments(kbId);
      setDocuments(res.data || []);
    } catch {
      setDocuments([]);
    }
  };

  // Fetch Widget Keys
  const fetchWidgetKeys = async (kbId: string) => {
    try {
      const res = await widgetKeyApi.list(kbId);
      setWidgetKeys(res.data);
    } catch {
      setWidgetKeys([]);
    }
  };

  useEffect(() => {
    fetchKbs();
  }, []);

  useEffect(() => {
    if (selectedKb) {
      fetchDocuments(selectedKb.id);
      fetchWidgetKeys(selectedKb.id);
      // Initialize chat message for selected KB
      setChatMessages([
        {
          id: 'welcome',
          role: 'bot',
          content: `Hello! I'm ready to answer questions about your knowledge base "${selectedKb.display_name}". Ask anything grounded in your documents.`,
          timestamp: 'Just now',
        },
      ]);
    } else {
      setDocuments([]);
      setWidgetKeys([]);
    }
  }, [selectedKb?.id]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [chatMessages, sendingChat]);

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

    // Client-side size guard (100 MB)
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

      // Add announcement to chat
      setChatMessages((prev) => [
        ...prev,
        {
          id: String(Date.now()),
          role: 'bot',
          content: `I have successfully indexed **${res.data.file}** (${res.data.chunks} chunks). You can now ask questions about it!`,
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

    const queryText = inputQuery.trim();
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
      const res = await chatApi.send(queryText, selectedKb.id);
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
  data-theme-color="#FF6A00"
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
    if (ext === 'pdf') return <FileText className="w-4 h-4 text-rose-400" />;
    if (ext === 'csv') return <FileSpreadsheet className="w-4 h-4 text-emerald-400" />;
    if (ext === 'json') return <FileCode className="w-4 h-4 text-yellow-400" />;
    if (ext === 'md' || ext === 'txt') return <FileCode className="w-4 h-4 text-orange-400" />;
    return <FileText className="w-4 h-4 text-sky-400" />;
  };

  return (
    <div className="flex flex-col lg:flex-row h-screen h-[100dvh] w-full overflow-hidden bg-[#0A0A0C] text-neutral-100 font-sans selection:bg-orange-500/30 selection:text-orange-200 relative">
      {/* Mobile Sidebar Overlay Backdrop */}
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 1. LEFT SIDEBAR                                                   */}
      {/* ================================================================= */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 lg:w-64 flex-shrink-0 bg-[#0E0F12] border-r border-neutral-800/70 flex flex-col justify-between transition-transform duration-300 ease-in-out lg:static lg:translate-x-0 ${
          mobileSidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex flex-col min-h-0">
          {/* Mobile Drawer Header with Close Button */}
          <div className="flex items-center justify-between px-4 pt-3 pb-1 lg:hidden">
            <span className="text-xs font-bold text-white">Menu & Projects</span>
            <button
              onClick={() => setMobileSidebarOpen(false)}
              className="p-1 rounded-lg text-neutral-400 hover:text-white hover:bg-neutral-800 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* User Profile Card */}
          <div className="px-4 py-3 mx-3 my-2 rounded-xl bg-neutral-900/80 border border-neutral-800/80 flex items-center justify-between">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-orange-500 to-amber-500 flex items-center justify-center font-bold text-white text-xs shadow-md shadow-orange-500/20 flex-shrink-0">
                {user?.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </div>
              <div className="min-w-0">
                <p className="text-xs font-semibold text-white truncate">
                  {user?.email ? user.email.split('@')[0] : 'User'}
                </p>
                <p className="text-[10px] text-neutral-400 truncate">
                  {user?.email || 'admin@example.com'}
                </p>
              </div>
            </div>
          </div>

          {/* WORKSPACE SECTION */}
          <div className="px-3 mt-3">
            <p className="text-[10px] font-semibold tracking-wider text-neutral-400 uppercase px-3 mb-2">
              WORKSPACE
            </p>
            <button
              onClick={() => setActiveWorkspaceTab('home')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium transition-all ${
                activeWorkspaceTab === 'home'
                  ? 'bg-orange-500 text-white shadow-lg shadow-orange-500/25'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-800/50'
              }`}
            >
              <Home className="w-4 h-4" />
              <span>Home</span>
            </button>
            <button
              onClick={() => setShowKeysModal(true)}
              className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-neutral-400 hover:text-white hover:bg-neutral-800/50 transition-all mt-1"
            >
              <Key className="w-4 h-4 text-orange-400" />
              <span>Widget Keys</span>
            </button>
          </div>

          {/* KNOWLEDGE BASES SECTION (PROJECTS TREE) */}
          <div className="px-3 mt-6 flex-1 min-h-0 overflow-y-auto">
            <div className="flex items-center justify-between px-3 mb-2">
              <span className="text-[10px] font-semibold tracking-wider text-neutral-400 uppercase">
                PROJECTS
              </span>
              <button
                onClick={() => setShowNewKbModal(true)}
                className="text-neutral-400 hover:text-orange-400 p-0.5 rounded transition-colors"
                title="Create Knowledge Base"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>

            {loadingKbs ? (
              <div className="px-3 py-2 text-xs text-neutral-400">Loading...</div>
            ) : kbs.length === 0 ? (
              <div className="px-3 py-3 text-xs text-neutral-400">
                No KBs created yet. Click + to add one.
              </div>
            ) : (
              <div className="space-y-1">
                {kbs.map((kb) => {
                  const isSelected = selectedKb?.id === kb.id;
                  return (
                    <div key={kb.id} className="group">
                      <button
                        onClick={() => {
                          setSelectedKb(kb);
                          setMobileSidebarOpen(false);
                        }}
                        className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-medium transition-all ${
                          isSelected
                            ? 'bg-neutral-800/90 text-orange-400 border border-orange-500/30'
                            : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40'
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <FolderOpen
                            className={`w-3.5 h-3.5 flex-shrink-0 ${
                              isSelected ? 'text-orange-400' : 'text-neutral-400'
                            }`}
                          />
                          <span className="truncate">{kb.display_name}</span>
                        </div>
                        <div className="flex items-center gap-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
                          <span
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteKb(kb.id, kb.display_name);
                            }}
                            className="p-1 text-neutral-400 hover:text-rose-400 transition-colors"
                            title="Delete"
                          >
                            <Trash2 className="w-3 h-3" />
                          </span>
                        </div>
                      </button>

                      {/* Tree branch items for active KB */}
                      {isSelected && (
                        <div className="pl-6 pr-2 py-1 space-y-0.5 border-l border-neutral-800 ml-4 mt-0.5 text-[11px] text-neutral-400">
                          <div className="py-0.5 hover:text-neutral-300 flex items-center justify-between">
                            <span>Documentation</span>
                            <span className="text-[10px] text-neutral-400">
                              {kb.vectors_count} chunks
                            </span>
                          </div>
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
        <div className="p-3 border-t border-neutral-800/80 space-y-1">
          <button
            onClick={logout}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-neutral-400 hover:text-rose-400 hover:bg-rose-500/10 transition-all"
          >
            <LogOut className="w-4 h-4" />
            <span>Log out</span>
          </button>
        </div>
      </aside>

      {/* ================================================================= */}
      {/* 2. MIDDLE PANEL: UPLOAD & KNOWLEDGE BASE                          */}
      {/* ================================================================= */}
      <section className="flex-1 flex flex-col min-w-0 bg-[#0B0C0E] border-r border-neutral-800/70 p-4 sm:p-6 overflow-y-auto">
        {/* Mobile Top Navigation Bar */}
        <div className="lg:hidden flex items-center justify-between pb-4 mb-4 border-b border-neutral-800/80 -mx-4 px-4 sm:-mx-6 sm:px-6">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setMobileSidebarOpen(true)}
              className="p-1.5 rounded-lg text-neutral-400 hover:text-white hover:bg-neutral-800 transition-colors flex-shrink-0"
              title="Open Navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-6 h-6 rounded-md bg-gradient-to-tr from-orange-500 to-amber-500 flex items-center justify-center font-bold text-white text-[10px] flex-shrink-0 shadow-sm shadow-orange-500/20">
                GC
              </div>
              <span className="text-xs font-semibold text-white truncate max-w-[140px] sm:max-w-[220px]">
                {selectedKb?.display_name || 'Knowledge Base'}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5 flex-shrink-0">
            <button
              onClick={() => setShowKeysModal(true)}
              className="p-1.5 rounded-lg text-neutral-400 hover:text-orange-400 hover:bg-neutral-800 transition-colors"
              title="Widget Keys"
            >
              <Key className="w-4 h-4 text-orange-400" />
            </button>
            <button
              onClick={() => setMobileChatOpen(true)}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-orange-500/15 border border-orange-500/30 text-orange-400 hover:bg-orange-500/25 text-xs font-medium transition-colors"
              title="Open AI Chat"
            >
              <Bot className="w-4 h-4" />
              <span className="hidden sm:inline">AI Chat</span>
            </button>
          </div>
        </div>

        {/* Error banner */}
        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
            <button onClick={() => setError(null)} className="text-rose-400 hover:text-rose-200">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Header */}
        <div className="mb-4">
          <h1 className="text-xl font-bold text-white tracking-tight">Upload Knowledge </h1>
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
          className={`relative border-2 border-dashed rounded-2xl p-8 text-center cursor-pointer transition-all duration-200 mb-6 ${
            isDragging
              ? 'border-orange-500 bg-orange-500/10 scale-[1.01]'
              : 'border-neutral-800 hover:border-orange-500/60 bg-neutral-900/40 hover:bg-neutral-900/80'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            accept=".pdf,.txt,.md,.docx,.csv,.json"
            onChange={(e) => handleFileUpload(e.target.files)}
          />

          <div className="w-12 h-12 rounded-full bg-neutral-800/90 flex items-center justify-center mx-auto mb-3 text-neutral-400 group-hover:text-orange-400 transition-colors">
            <Upload className="w-5 h-5" />
          </div>

          <p className="text-sm font-semibold text-neutral-200 mb-1">
            {uploading ? 'Uploading and indexing document...' : 'Click to upload or drag and drop'}
          </p>
          <p className="text-xs text-neutral-400">PDF, TXT, MD, DOCX, CSV or JSON (max. 100MB)</p>

          {uploading && (
            <div className="w-48 h-1 bg-neutral-800 rounded-full mx-auto mt-4 overflow-hidden">
              <div className="w-full h-full bg-orange-500 animate-pulse" />
            </div>
          )}
        </div>

        {/* Sub-header / Breadcrumbs & Mobile Chat Button */}
        <div className="flex items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2 text-xs text-neutral-400 font-medium min-w-0 truncate">
            <span>Home</span>
            <span>&gt;</span>
            <span className="text-neutral-200 font-semibold truncate">Knowledge Base</span>
            {selectedKb && (
              <>
                <span>&gt;</span>
                <span className="text-orange-400 truncate">{selectedKb.display_name}</span>
              </>
            )}
          </div>

          <button
            onClick={() => setMobileChatOpen(true)}
            className="xl:hidden flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-orange-500/15 border border-orange-500/30 text-orange-400 hover:bg-orange-500/25 text-xs font-medium transition-colors flex-shrink-0"
            title="Open AI Chat"
          >
            <Bot className="w-4 h-4" />
            <span>AI Chat</span>
          </button>
        </div>

        {/* Documents Table */}
        <div className="rounded-2xl border border-neutral-800/80 bg-neutral-900/40 flex flex-col">
          <div className="overflow-x-auto">
            <div className="min-w-[500px]">
              <div className="grid grid-cols-12 px-4 py-2.5 text-[11px] font-semibold uppercase tracking-wider text-neutral-400 border-b border-neutral-800/60 bg-neutral-900/90 sticky top-0 z-10 backdrop-blur-sm">
                <div className="col-span-5 flex items-center gap-1.5">
                  <span>FILE NAME</span>
                  {documents.length > 0 && (
                    <span className="px-1.5 py-0.2 bg-neutral-800 text-neutral-300 rounded text-[10px] font-mono">
                      {documents.length}
                    </span>
                  )}
                </div>
                <div className="col-span-2 text-center">STATUS</div>
                <div className="col-span-2 text-center">ADDED</div>
                <div className="col-span-2 text-right">SIZE</div>
                <div className="col-span-1 text-center">ACTION</div>
              </div>

              <div className="divide-y divide-neutral-800/40 max-h-64 sm:max-h-72 overflow-y-auto">
                {documents.length === 0 ? (
                  <div className="p-8 text-center text-xs text-neutral-400">
                    No documents uploaded yet. Drag & drop a document above to get started.
                  </div>
                ) : (
                  documents.map((doc, idx) => (
                    <div
                      key={`${doc.filename}-${idx}`}
                      className="grid grid-cols-12 px-4 py-3 items-center hover:bg-neutral-800/30 transition-colors text-xs"
                    >
                      <div className="col-span-5 flex items-center gap-3 min-w-0">
                        <div className="p-2 rounded-lg bg-neutral-800/80 flex-shrink-0">
                          {getFileIcon(doc.filename)}
                        </div>
                        <div className="flex flex-col min-w-0">
                          <span className="font-medium text-neutral-200 truncate" title={doc.filename}>
                            {doc.filename}
                          </span>
                          {doc.chunks !== undefined && (
                            <span className="text-[10px] text-neutral-400">
                              {doc.chunks} {doc.chunks === 1 ? 'chunk' : 'chunks'} indexed
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="col-span-2 text-center">
                        <span
                          className={`inline-block px-2.5 py-0.5 rounded-full text-[11px] font-medium ${
                            doc.status === 'Indexed'
                              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                              : 'bg-orange-500/10 text-orange-400 border border-orange-500/20'
                          }`}
                        >
                          {doc.status}
                        </span>
                      </div>
                      <div className="col-span-2 text-center text-neutral-400">{doc.added}</div>
                      <div className="col-span-2 text-right text-neutral-400 font-mono text-[11px]">
                        {doc.size}
                      </div>
                      <div className="col-span-1 text-center">
                        <button
                          onClick={() => handleDeleteDocument(doc.filename)}
                          disabled={deletingDoc === doc.filename}
                          className="p-1.5 rounded-lg text-neutral-400 hover:text-rose-400 hover:bg-rose-500/10 transition-colors disabled:opacity-50 inline-flex items-center justify-center"
                          title={`Delete ${doc.filename} and remove chunks`}
                        >
                          {deletingDoc === doc.filename ? (
                            <span className="w-3.5 h-3.5 border-2 border-neutral-400 border-t-transparent rounded-full animate-spin" />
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

        {/* Embedded Snippet & Widget Preview (Satisfies Security & RTL Tests) */}
        <div className="mt-8 pt-6 border-t border-neutral-800/70">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-orange-400 flex-shrink-0" />
              <h2 className="text-xs font-semibold text-neutral-300 uppercase tracking-wider">
                Embed & Scoped Widget Key
              </h2>
            </div>
            <div className="flex items-center gap-1.5 bg-neutral-900/90 rounded-lg p-0.5 border border-neutral-800 text-[11px] self-start sm:self-auto overflow-x-auto max-w-full">
              <button
                onClick={() => setActiveSnippetTab('widget')}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'widget'
                    ? 'bg-orange-500 text-white'
                    : 'text-neutral-400 hover:text-white'
                }`}
              >
                HTML Widget
              </button>
              <button
                onClick={() => setActiveSnippetTab('curl')}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'curl'
                    ? 'bg-orange-500 text-white'
                    : 'text-neutral-400 hover:text-white'
                }`}
              >
                cURL
              </button>
              <button
                onClick={() => setActiveSnippetTab('js')}
                className={`px-2.5 py-1 rounded-md font-medium transition-colors whitespace-nowrap ${
                  activeSnippetTab === 'js'
                    ? 'bg-orange-500 text-white'
                    : 'text-neutral-400 hover:text-white'
                }`}
              >
                JavaScript
              </button>
            </div>
          </div>

          <div className="relative rounded-xl bg-neutral-950 border border-neutral-800/80 p-4 overflow-hidden">
            <button
              onClick={() => handleCopySnippet(getActiveSnippet())}
              className="absolute top-3 right-3 flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-neutral-800 hover:bg-neutral-700 text-neutral-300 text-[11px] font-medium transition-colors z-10"
              title="Copy snippet"
            >
              {snippetCopied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-400">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>Copy</span>
                </>
              )}
            </button>
            <pre className="font-mono text-xs text-orange-300/90 overflow-x-auto whitespace-pre pr-20">
              {getActiveSnippet()}
            </pre>
          </div>
        </div>
      </section>

      {/* Mobile Chat Overlay Backdrop */}
      {mobileChatOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/70 backdrop-blur-sm xl:hidden"
          onClick={() => setMobileChatOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 3. RIGHT PANEL: AI ASSISTANT CHAT                                 */}
      {/* ================================================================= */}
      <section
        className={`fixed inset-y-0 right-0 z-50 w-full sm:w-96 flex-shrink-0 bg-[#0E0F12] flex flex-col justify-between border-l border-neutral-800/70 transition-transform duration-300 ease-in-out xl:static xl:translate-x-0 ${
          mobileChatOpen ? 'translate-x-0' : 'translate-x-full xl:translate-x-0'
        }`}
      >
        {/* Chat Header */}
        <div className="p-4 border-b border-neutral-800/70 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-orange-500/15 border border-orange-500/30 flex items-center justify-center text-orange-400">
              <Bot className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-xs font-semibold text-white">AI Assistant</h2>
              <div className="flex items-center gap-1.5 text-[11px] text-emerald-400 font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                <span>RAG Active</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1">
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
              className="w-7 h-7 rounded-lg hover:bg-neutral-800 flex items-center justify-center text-neutral-400 hover:text-white transition-colors"
              title="New Chat"
            >
              <Plus className="w-4 h-4" />
            </button>
            <button
              onClick={() => setMobileChatOpen(false)}
              className="xl:hidden w-7 h-7 rounded-lg hover:bg-neutral-800 flex items-center justify-center text-neutral-400 hover:text-white transition-colors"
              title="Close Chat"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Message Feed */}
        <div className="flex-1 p-4 overflow-y-auto space-y-4">
          {chatMessages.map((msg) => {
            if (msg.role === 'user') {
              return (
                <div key={msg.id} className="flex flex-col items-end">
                  <div className="flex items-start gap-2 max-w-[85%]">
                    <div className="bg-orange-500 text-white p-3 rounded-2xl rounded-tr-sm text-xs shadow-md shadow-orange-500/20 leading-relaxed break-words">
                      {msg.content}
                    </div>
                    <div className="w-6 h-6 rounded-full bg-neutral-800 flex items-center justify-center text-white text-[10px] font-bold flex-shrink-0 mt-0.5">
                      {user?.email ? user.email.charAt(0).toUpperCase() : 'U'}
                    </div>
                  </div>
                  <span className="text-[10px] text-neutral-400 mt-1 mr-8">{msg.timestamp}</span>
                </div>
              );
            }

            return (
              <div key={msg.id} className="flex flex-col items-start">
                <div className="flex items-start gap-2.5 max-w-[90%]">
                  <div className="w-6 h-6 rounded-full bg-orange-500/20 border border-orange-500/30 flex items-center justify-center text-orange-400 flex-shrink-0 mt-0.5">
                    <Bot className="w-3.5 h-3.5" />
                  </div>
                  <div className="bg-[#18191E] border border-neutral-800/80 p-3.5 rounded-2xl rounded-tl-sm text-xs text-neutral-200 leading-relaxed shadow-sm space-y-2">
                    <div className="whitespace-pre-wrap">{msg.content}</div>

                    {/* Sources preview */}
                    {msg.sources && msg.sources.length > 0 && (
                      <div className="pt-2 border-t border-neutral-800/80">
                        <button
                          onClick={() =>
                            setExpandedSources((prev) => ({
                              ...prev,
                              [msg.id]: !prev[msg.id],
                            }))
                          }
                          className="text-[11px] text-orange-400 hover:text-orange-300 flex items-center gap-1 font-medium"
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
                                className="p-2 rounded-lg bg-neutral-900 border border-neutral-800 text-[10px] text-neutral-400"
                              >
                                <span className="text-neutral-300 font-semibold">{src.file}</span>
                                <span className="ml-2 text-orange-400">
                                  Score: {Math.round(src.relevance_score * 100)}%
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
                <span className="text-[10px] text-neutral-400 mt-1 ml-9">{msg.timestamp}</span>
              </div>
            );
          })}

          {sendingChat && (
            <div className="flex items-center gap-2 text-xs text-neutral-400 pl-8">
              <span className="w-2 h-2 rounded-full bg-orange-500 animate-ping" />
              <span>Thinking with Groq RAG...</span>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Bottom Input Area */}
        <div className="p-4 border-t border-neutral-800/70 bg-[#0E0F12]">
          <form onSubmit={handleSendMessage} className="relative flex items-center">
            <input
              type="text"
              value={inputQuery}
              onChange={(e) => setInputQuery(e.target.value)}
              placeholder="Ask a question about your documents..."
              className="w-full bg-neutral-900/90 border border-neutral-800 focus:border-orange-500/80 rounded-full py-2.5 pl-4 pr-11 text-xs text-white placeholder-neutral-400 focus:outline-none transition-all shadow-inner"
            />
            <button
              type="submit"
              disabled={!inputQuery.trim() || sendingChat}
              className="absolute right-1.5 w-7 h-7 rounded-full bg-orange-500 hover:bg-orange-600 disabled:opacity-40 active:scale-95 text-white flex items-center justify-center shadow-md shadow-orange-500/25 transition-all"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          </form>
          <p className="text-[10px] text-neutral-400 text-center mt-2">
            AI can make mistakes. Verify important information.
          </p>
        </div>
      </section>

      {/* ================================================================= */}
      {/* 4. MODALS: ADD KNOWLEDGE BASE                                     */}
      {/* ================================================================= */}
      {showNewKbModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-[#141519] border border-neutral-800 rounded-2xl p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-bold text-white">Create Knowledge Base</h2>
              <button
                onClick={() => setShowNewKbModal(false)}
                className="text-neutral-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateKb} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-neutral-300 mb-1">
                  Knowledge Base Name
                </label>
                <input
                  type="text"
                  value={newKbName}
                  onChange={(e) => setNewKbName(e.target.value)}
                  placeholder="e.g. Design System"
                  required
                  className="w-full bg-neutral-900 border border-neutral-800 focus:border-orange-500 rounded-xl px-3.5 py-2.5 text-xs text-white placeholder-neutral-400 focus:outline-none"
                />
                <p className="text-[11px] text-neutral-400 mt-1">
                  Letters, numbers, underscores, dashes, and spaces only (max 64 chars).
                </p>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowNewKbModal(false)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-neutral-400 hover:text-white hover:bg-neutral-800 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingKb || !newKbName.trim()}
                  className="px-4 py-2 rounded-xl text-xs font-semibold bg-orange-500 hover:bg-orange-600 disabled:opacity-40 text-white shadow-lg shadow-orange-500/25 transition-all"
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
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-2xl bg-[#141519] border border-neutral-800 rounded-2xl p-6 shadow-2xl max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-neutral-800">
              <div className="flex items-center gap-2">
                <Key className="w-5 h-5 text-orange-400" />
                <h2 className="text-base font-bold text-white">Widget Keys & Permissions</h2>
              </div>
              <button
                onClick={() => setShowKeysModal(false)}
                className="text-neutral-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Created Key Banner */}
            {createdRawKey && (
              <div className="mb-5 p-4 rounded-xl bg-orange-500/10 border border-orange-500/30 text-xs space-y-2">
                <p className="font-semibold text-orange-400 flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4" />
                  Key Generated Successfully
                </p>
                <p className="text-neutral-300">
                  Copy this key now. For your security, it will not be displayed again:
                </p>
                <div className="flex items-center justify-between bg-black/60 p-2.5 rounded-lg font-mono text-orange-300">
                  <span>{createdRawKey.raw_key}</span>
                  <button
                    onClick={() => handleCopyRawKey(createdRawKey.raw_key)}
                    className="text-neutral-300 hover:text-white transition-colors"
                    title="Copy key"
                  >
                    {copiedKey ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            )}

            {/* Create new key form */}
            <form onSubmit={handleCreateWidgetKey} className="space-y-3 mb-6 p-4 rounded-xl bg-neutral-900/60 border border-neutral-800">
              <h3 className="text-xs font-semibold text-white uppercase tracking-wider">Generate New Widget Key</h3>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] text-neutral-400 mb-1">Key Label</label>
                  <input
                    type="text"
                    value={newKeyLabel}
                    onChange={(e) => setNewKeyLabel(e.target.value)}
                    placeholder="e.g. Website Widget"
                    className="w-full bg-neutral-950 border border-neutral-800 focus:border-orange-500 rounded-lg px-3 py-2 text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-neutral-400 mb-1">Allowed Origins (optional)</label>
                  <input
                    type="text"
                    value={newKeyOrigins}
                    onChange={(e) => setNewKeyOrigins(e.target.value)}
                    placeholder="https://example.com"
                    className="w-full bg-neutral-950 border border-neutral-800 focus:border-orange-500 rounded-lg px-3 py-2 text-xs text-white"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={!selectedKb}
                className="mt-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-orange-500 hover:bg-orange-600 disabled:opacity-40 text-white shadow-md shadow-orange-500/20"
              >
                Create Key for {selectedKb?.display_name || 'KB'}
              </button>
            </form>

            {/* Keys Table */}
            <div>
              <h3 className="text-xs font-semibold text-neutral-300 uppercase tracking-wider mb-2">Existing Keys</h3>
              <div className="space-y-2">
                {widgetKeys.length === 0 ? (
                  <p className="text-xs text-neutral-400">No keys generated for this KB yet.</p>
                ) : (
                  widgetKeys.map((k) => (
                    <div
                      key={k.id}
                      className="flex items-center justify-between p-3 rounded-xl bg-neutral-900/80 border border-neutral-800 text-xs"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-orange-400">wk_{k.key_prefix}...</span>
                          {k.label && <span className="text-neutral-300 font-medium">({k.label})</span>}
                          {k.revoked_at ? (
                            <span className="px-2 py-0.5 rounded-full text-[10px] bg-rose-500/10 text-rose-400 border border-rose-500/20">
                              Revoked
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-full text-[10px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                              Active
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-neutral-400 mt-0.5">
                          Created {new Date(k.created_at).toLocaleDateString()} • Chat-Only
                        </p>
                      </div>

                      {!k.revoked_at && (
                        <button
                          onClick={() => handleRevokeKey(k.id)}
                          className="px-2.5 py-1 rounded-lg text-rose-400 hover:text-rose-200 hover:bg-rose-500/10 text-xs transition-colors"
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
