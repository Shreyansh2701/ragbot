import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BarChart3,
  BookOpen,
  Bot,
  FolderOpen,
  LifeBuoy,
  LogOut,
  Menu,
  Plus,
  Settings,
  Users,
  Webhook,
  X,
} from 'lucide-react';
import { chatApi, kbApi, uploadApi, widgetKeyApi, workspaceApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import {
  ActivityEvent,
  ChatMessage,
  DocItem,
  FeedbackItem,
  KBEnvironment,
  KnowledgeBase,
  WidgetKey,
  Workspace,
  WorkspaceMembersResponse,
} from '../types';
import { buildChatHistory } from '../utils/chatHistory';
import { BrandMark } from '../components/BrandMark';
import { ThemeToggle } from '../components/ThemeToggle';
import { ChatPanel, QueuedChatQuery } from '../components/ChatPanel';
import { CreateKbModal } from '../components/CreateKbModal';
import { DocumentsTab } from '../components/DocumentsTab';
import { EmbedAndKeysTab } from '../components/EmbedAndKeysTab';
import { CompactOnboardingBar, OnboardingCard } from '../components/OnboardingCard';
import { EnvironmentBadge, KBStateBadge, StatusDot } from '../components/StatusBadge';
import {
  ActivityView,
  ApiWebhooksView,
  KBListView,
  KBSettingsTab,
  MembersView,
  SettingsView,
  SupportView,
  UsageView,
} from '../components/WorkspacePages';

type NavSection = 'kbs' | 'usage' | 'members' | 'api' | 'activity' | 'support' | 'settings';
type KbDetailTab = 'documents' | 'chat' | 'embed' | 'settings';

const VALID_NAVS = new Set<NavSection>([
  'kbs',
  'usage',
  'members',
  'api',
  'activity',
  'support',
  'settings',
]);
const VALID_KB_TABS = new Set<KbDetailTab>(['documents', 'chat', 'embed', 'settings']);

function parseRouteFromSearch(search: string): {
  nav: NavSection;
  kbId: string | null;
  tab: KbDetailTab;
} {
  const params = new URLSearchParams(search);
  const rawNav = params.get('nav') as NavSection | null;
  const rawKbId = params.get('kb');
  const rawTab = params.get('tab') as KbDetailTab | null;

  const kbId = rawKbId && rawKbId.trim() ? rawKbId.trim() : null;
  const nav: NavSection = kbId ? 'kbs' : rawNav && VALID_NAVS.has(rawNav) ? rawNav : 'kbs';
  const tab: KbDetailTab = rawTab && VALID_KB_TABS.has(rawTab) ? rawTab : 'documents';
  return { nav, kbId, tab };
}

function writeUrlState(
  state: { nav: NavSection; kbId: string | null; tab: KbDetailTab },
  { replace = false }: { replace?: boolean } = {}
): void {
  const params = new URLSearchParams();
  if (state.nav !== 'kbs') {
    params.set('nav', state.nav);
  } else if (state.kbId) {
    params.set('kb', state.kbId);
    if (state.tab !== 'documents') {
      params.set('tab', state.tab);
    }
  }
  const qs = params.toString();
  const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash}`;
  const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (nextUrl === currentUrl) return;
  if (replace) {
    window.history.replaceState(null, '', nextUrl);
  } else {
    window.history.pushState(null, '', nextUrl);
  }
}

export const AdminPage: React.FC = () => {
  let user: { id: string; email: string } | null = null;
  let logout: () => void = () => { };
  try {
    const auth = useAuth();
    user = auth.user;
    logout = auth.logout;
  } catch {
    // Isolated testing without AuthProvider
  }

  const { theme } = useTheme();

  const initialRoute = useRef(parseRouteFromSearch(window.location.search)).current;

  // Workspace & navigation state
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [activeNav, setActiveNav] = useState<NavSection>(initialRoute.nav);
  const [kbViewMode, setKbViewMode] = useState<'list' | 'detail'>(
    initialRoute.kbId ? 'detail' : 'list'
  );
  const [kbTab, setKbTab] = useState<KbDetailTab>(initialRoute.tab);

  // Knowledge bases state
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [selectedKb, setSelectedKb] = useState<KnowledgeBase | null>(null);
  const [loadingKbs, setLoadingKbs] = useState(true);
  const [showNewKbModal, setShowNewKbModal] = useState(false);
  const [creatingKb, setCreatingKb] = useState(false);
  const [usingSample, setUsingSample] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Documents & keys state
  const [documents, setDocuments] = useState<DocItem[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadState, setUploadState] = useState<{
    filename: string;
    sizeBytes: number;
    percent: number;
    stageLabel: string;
  } | null>(null);
  const [deletingDocId, setDeletingDocId] = useState<string | null>(null);
  const [retryingDocId, setRetryingDocId] = useState<string | null>(null);
  const [widgetKeys, setWidgetKeys] = useState<WidgetKey[]>([]);
  const [allWorkspaceKeys, setAllWorkspaceKeys] = useState<WidgetKey[]>([]);

  // Activity / feedback / members state
  const [activityEvents, setActivityEvents] = useState<ActivityEvent[]>([]);
  const [feedbackItems, setFeedbackItems] = useState<FeedbackItem[]>([]);
  const [membersData, setMembersData] = useState<WorkspaceMembersResponse | null>(null);
  const [loadingMembers, setLoadingMembers] = useState(false);

  // Chat state
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [sendingChat, setSendingChat] = useState(false);
  const [queuedQueries, setQueuedQueries] = useState<QueuedChatQuery[]>([]);

  // Responsive drawer state
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileChatOpen, setMobileChatOpen] = useState(false);

  const docsAbortRef = useRef<AbortController | null>(null);
  const keysAbortRef = useRef<AbortController | null>(null);
  const docsCacheRef = useRef<Record<string, DocItem[]>>({});
  const keysCacheRef = useRef<Record<string, WidgetKey[]>>({});
  const requestedKbIdRef = useRef<string | null>(initialRoute.kbId);
  const kbsRef = useRef<KnowledgeBase[]>(kbs);
  const selectedKbRef = useRef<KnowledgeBase | null>(selectedKb);
  const chatMessagesRef = useRef<ChatMessage[]>(chatMessages);
  const sendingChatRef = useRef(false);
  const chatQueueRef = useRef<QueuedChatQuery[]>([]);
  const chatQueueSeqRef = useRef(0);
  const chatSessionGenRef = useRef(0);
  kbsRef.current = kbs;
  selectedKbRef.current = selectedKb;
  chatMessagesRef.current = chatMessages;

  const replaceChatMessages = (next: ChatMessage[]) => {
    chatMessagesRef.current = next;
    setChatMessages(next);
  };

  const appendChatMessage = (msg: ChatMessage) => {
    const next = [...chatMessagesRef.current, msg];
    chatMessagesRef.current = next;
    setChatMessages(next);
  };

  const resetChatQueueAndSession = () => {
    chatSessionGenRef.current += 1;
    chatQueueRef.current = [];
    setQueuedQueries([]);
    sendingChatRef.current = false;
    setSendingChat(false);
  };

  const refreshWorkspace = async () => {
    try {
      const res = await workspaceApi.get();
      setWorkspace(res.data);
    } catch {
      // Non-fatal in isolated tests
    }
  };

  const fetchKbs = async (preferSelectId?: string) => {
    try {
      setLoadingKbs(true);
      const res = await kbApi.list();
      const list = res.data || [];
      setKbs(list);
      const pendingId = requestedKbIdRef.current;
      const targetId = preferSelectId ?? pendingId ?? selectedKbRef.current?.id;
      if (targetId) {
        const match = list.find((k) => k.id === targetId) || null;
        setSelectedKb(match);
        if (match) {
          requestedKbIdRef.current = null;
        } else if (pendingId && targetId === pendingId) {
          requestedKbIdRef.current = null;
          setKbViewMode('list');
          writeUrlState({ nav: activeNav, kbId: null, tab: 'documents' }, { replace: true });
        }
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to load knowledge bases.');
    } finally {
      setLoadingKbs(false);
    }
  };

  const fetchDocuments = async (kbId: string, silent = false) => {
    docsAbortRef.current?.abort();
    const controller = new AbortController();
    docsAbortRef.current = controller;
    if (!silent) setLoadingDocs(true);
    try {
      const res = await kbApi.listDocuments(kbId, controller.signal);
      if (docsAbortRef.current === controller) {
        const list = res.data || [];
        docsCacheRef.current[kbId] = list;
        setDocuments(list);
      }
    } catch (err: unknown) {
      const e = err as { name?: string; code?: string };
      if (e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED') return;
      if (docsAbortRef.current === controller && !docsCacheRef.current[kbId]) {
        setDocuments([]);
      }
    } finally {
      if (docsAbortRef.current === controller) setLoadingDocs(false);
    }
  };

  const fetchWidgetKeys = async (kbId: string) => {
    keysAbortRef.current?.abort();
    const controller = new AbortController();
    keysAbortRef.current = controller;
    try {
      const res = await widgetKeyApi.list(kbId, controller.signal);
      if (keysAbortRef.current === controller) {
        const list = res.data || [];
        keysCacheRef.current[kbId] = list;
        setWidgetKeys(list);
      }
    } catch (err: unknown) {
      const e = err as { name?: string; code?: string };
      if (e?.name === 'CanceledError' || e?.code === 'ERR_CANCELED') return;
      if (keysAbortRef.current === controller && !keysCacheRef.current[kbId]) {
        setWidgetKeys([]);
      }
    }
  };

  useEffect(() => {
    refreshWorkspace();
    fetchKbs();
  }, []);

  useEffect(() => {
    const handlePopState = () => {
      const parsed = parseRouteFromSearch(window.location.search);
      setActiveNav(parsed.nav);
      setKbTab(parsed.tab);
      if (parsed.kbId) {
        requestedKbIdRef.current = parsed.kbId;
        setKbViewMode('detail');
        const match = kbsRef.current.find((k) => k.id === parsed.kbId) || null;
        if (match) {
          setSelectedKb(match);
          requestedKbIdRef.current = null;
        }
      } else {
        requestedKbIdRef.current = null;
        setKbViewMode('list');
      }
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  useEffect(() => {
    if (selectedKb) {
      const cachedDocs = docsCacheRef.current[selectedKb.id];
      const cachedKeys = keysCacheRef.current[selectedKb.id];
      setDocuments(cachedDocs || []);
      setWidgetKeys(cachedKeys || []);
      if (cachedDocs !== undefined) setLoadingDocs(false);
      fetchDocuments(selectedKb.id, cachedDocs !== undefined);
      fetchWidgetKeys(selectedKb.id);
      resetChatQueueAndSession();
      replaceChatMessages([
        {
          id: 'welcome',
          role: 'bot',
          content: selectedKb.indexed_document_count > 0
            ? `Ready to answer questions about "${selectedKb.display_name}". Ask anything grounded in your documents.`
            : `Upload and index a document in "${selectedKb.display_name}" to start chatting.`,
          timestamp: 'Just now',
        },
      ]);
      return () => {
        docsAbortRef.current?.abort();
        keysAbortRef.current?.abort();
      };
    } else {
      resetChatQueueAndSession();
      setDocuments([]);
      setWidgetKeys([]);
      setLoadingDocs(false);
    }
  }, [selectedKb?.id]);

  // DOC-1: Poll live status while any document is actively indexing or deleting
  // (skipped while an active upload stream is already pushing stage updates)
  useEffect(() => {
    if (!selectedKb || uploading) return;
    const active = documents.some((d) =>
      ['queued', 'uploading', 'parsing', 'chunking', 'embedding', 'deleting'].includes(d.stage)
    );
    if (!active) return;
    const timer = setInterval(() => {
      fetchDocuments(selectedKb.id);
      fetchKbs(selectedKb.id);
    }, 2000);
    return () => clearInterval(timer);
  }, [selectedKb?.id, documents, uploading]);

  const fetchMembers = async () => {
    setLoadingMembers(true);
    try {
      const res = await workspaceApi.listMembers();
      setMembersData(res.data);
    } catch {
      // Non-fatal in isolated tests or non-admin roles
    } finally {
      setLoadingMembers(false);
    }
  };

  useEffect(() => {
    if (activeNav === 'api') {
      widgetKeyApi.listAll().then((r) => setAllWorkspaceKeys(r.data || [])).catch(() => { });
    } else if (activeNav === 'activity') {
      workspaceApi.activity().then((r) => setActivityEvents(r.data || [])).catch(() => { });
      workspaceApi.feedback().then((r) => setFeedbackItems(r.data || [])).catch(() => { });
    } else if (activeNav === 'members') {
      fetchMembers();
    }
  }, [activeNav]);

  const navigateToNav = (nav: NavSection) => {
    requestedKbIdRef.current = null;
    setActiveNav(nav);
    if (nav === 'kbs') {
      setKbViewMode('list');
    }
    setMobileSidebarOpen(false);
    writeUrlState({ nav, kbId: null, tab: 'documents' });
  };

  const openKbDetail = (kb: KnowledgeBase, tab: KbDetailTab = 'documents') => {
    requestedKbIdRef.current = null;
    setSelectedKb(kb);
    setActiveNav('kbs');
    setKbViewMode('detail');
    setKbTab(tab);
    setMobileSidebarOpen(false);
    writeUrlState({ nav: 'kbs', kbId: kb.id, tab });
  };

  const selectKbTab = (tab: KbDetailTab) => {
    setKbTab(tab);
    if (selectedKbRef.current) {
      writeUrlState({ nav: 'kbs', kbId: selectedKbRef.current.id, tab });
    }
  };

  const openCreateKbModal = () => {
    if (!canEditKb) {
      setError(`You don't have permission to create knowledge bases (your role is '${role}').`);
      return;
    }
    setShowNewKbModal(true);
  };

  // Create KB and auto-advance to Documents upload tab
  const handleCreateKb = async (name: string, environment: KBEnvironment) => {
    if (!canEditKb) {
      const msg = `You don't have permission to create knowledge bases (your role is '${role}').`;
      setError(msg);
      throw new Error(msg);
    }
    setCreatingKb(true);
    setError(null);
    try {
      const res = await kbApi.create(name, environment);
      setShowNewKbModal(false);
      await Promise.all([fetchKbs(res.data.id), refreshWorkspace()]);
      openKbDetail(res.data, 'documents');
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to create knowledge base.');
      throw err;
    } finally {
      setCreatingKb(false);
    }
  };

  // Use a sample document (creates a test KB if needed and ingests bundled sample)
  const handleUseSampleDocument = async () => {
    if (!canEditKb) {
      setError(`You don't have permission to ingest documents (your role is '${role}').`);
      return;
    }
    setUsingSample(true);
    setError(null);
    try {
      let targetKb = selectedKb;
      if (!targetKb) {
        const res = await kbApi.create('Sample Knowledge Base', 'test');
        targetKb = res.data;
      }
      await kbApi.ingestSampleDocument(targetKb.id);
      await Promise.all([fetchKbs(targetKb.id), refreshWorkspace()]);
      openKbDetail(targetKb, 'documents');
      await fetchDocuments(targetKb.id);
      setChatMessages([
        {
          id: String(Date.now()),
          role: 'bot',
          content: 'Sample document indexed! Try asking: "What are the support hours?" or "How do test and live environments work?"',
          timestamp: 'Just now',
        },
      ]);
      setMobileChatOpen(true);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to ingest sample document.');
    } finally {
      setUsingSample(false);
    }
  };

  const handleDeleteKb = async (kb: KnowledgeBase) => {
    if (!canEditKb) {
      setError(`You don't have permission to delete knowledge bases (your role is '${role}').`);
      return;
    }
    if (!confirm(`Delete "${kb.display_name}"? This permanently removes all documents and keys.`)) {
      return;
    }
    try {
      await kbApi.delete(kb.id);
      if (selectedKb?.id === kb.id) {
        requestedKbIdRef.current = null;
        setSelectedKb(null);
        setKbViewMode('list');
        writeUrlState({ nav: 'kbs', kbId: null, tab: 'documents' }, { replace: true });
      }
      await Promise.all([fetchKbs(), refreshWorkspace()]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to delete knowledge base.');
    }
  };

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0 || !selectedKb) return;
    if (!canEditKb) {
      setError(`You don't have permission to upload documents (your role is '${role}').`);
      return;
    }
    setError(null);
    const file = files[0];
    const MAX_MB = 100;
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`File is too large (${(file.size / (1024 * 1024)).toFixed(1)} MB). Max is ${MAX_MB} MB.`);
      return;
    }

    const wasFirstDoc = selectedKb.indexed_document_count === 0;
    const kbId = selectedKb.id;
    setUploading(true);
    setUploadState({
      filename: file.name,
      sizeBytes: file.size,
      percent: 1,
      stageLabel: 'Uploading',
    });

    try {
      const res = await uploadApi.upload(
        file,
        kbId,
        (transferPct) => {
          // Map HTTP byte transfer to 1%..25% so streamed server stages carry 25%..100%
          const scaled = Math.max(1, Math.min(25, Math.round(transferPct * 0.25)));
          setUploadState((prev) =>
            prev
              ? {
                ...prev,
                percent: Math.max(prev.percent, scaled),
                stageLabel: transferPct < 100 ? 'Uploading' : 'Processing',
              }
              : null
          );
        },
        (stageEvt) => {
          setUploadState((prev) =>
            prev
              ? {
                ...prev,
                percent: Math.max(prev.percent, stageEvt.progress || 0),
                stageLabel: stageEvt.status || prev.stageLabel,
              }
              : null
          );
        }
      );
      setUploadState((prev) => (prev ? { ...prev, percent: 100, stageLabel: 'Indexed' } : null));
      await Promise.all([
        fetchDocuments(kbId),
        fetchKbs(kbId),
        refreshWorkspace(),
      ]);
      if (res.data.stage === 'indexed' && wasFirstDoc) {
        setChatMessages((prev) => [
          ...prev,
          {
            id: String(Date.now()),
            role: 'bot',
            content: `Indexed ${res.data.file} (${res.data.chunks} chunks). You can now ask questions grounded in this document.`,
            timestamp: 'Just now',
          },
        ]);
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } }; message?: string };
      setError(axiosErr.response?.data?.detail || axiosErr.message || 'Upload failed.');
    } finally {
      setUploading(false);
      setUploadState(null);
    }
  };

  const handleRetryDoc = async (docId: string) => {
    if (!selectedKb) return;
    if (!canEditKb) {
      setError(`You don't have permission to retry ingestion (your role is '${role}').`);
      return;
    }
    setRetryingDocId(docId);
    setError(null);
    try {
      await kbApi.retryDocument(docId);
      await Promise.all([fetchDocuments(selectedKb.id), fetchKbs(selectedKb.id), refreshWorkspace()]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Retry failed.');
      await fetchDocuments(selectedKb.id);
    } finally {
      setRetryingDocId(null);
    }
  };

  const handleDeleteDoc = async (doc: DocItem) => {
    if (!selectedKb) return;
    if (!canEditKb) {
      setError(`You don't have permission to delete documents (your role is '${role}').`);
      return;
    }
    setDeletingDocId(doc.id);
    setDocuments((prev) =>
      prev.map((d) => (d.id === doc.id ? { ...d, stage: 'deleting', status: 'Deleting...' } : d))
    );
    try {
      if (doc.id.startsWith('legacy:') || doc.id.startsWith('qdrant:')) {
        await kbApi.deleteDocument(selectedKb.id, doc.filename);
      } else {
        await kbApi.deleteDocumentById(doc.id);
      }
      await Promise.all([fetchDocuments(selectedKb.id), fetchKbs(selectedKb.id), refreshWorkspace()]);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr.response?.data?.detail || 'Failed to purge document.');
      await fetchDocuments(selectedKb.id);
    } finally {
      setDeletingDocId(null);
    }
  };

  const handleRemoveQueuedQuery = (id: string) => {
    const next = chatQueueRef.current.filter((item) => item.id !== id);
    chatQueueRef.current = next;
    setQueuedQueries(next);
  };

  const handleSendMessage = async (queryText: string) => {
    if (!selectedKb) return;
    const kbId = selectedKb.id;

    if (sendingChatRef.current) {
      chatQueueSeqRef.current += 1;
      const queuedItem: QueuedChatQuery = {
        id: `q-${chatQueueSeqRef.current}`,
        text: queryText,
      };
      const nextQueue = [...chatQueueRef.current, queuedItem];
      chatQueueRef.current = nextQueue;
      setQueuedQueries(nextQueue);
      return;
    }

    const sessionGen = chatSessionGenRef.current;
    sendingChatRef.current = true;
    setSendingChat(true);

    let currentQuery: string | undefined = queryText;
    try {
      while (currentQuery !== undefined) {
        if (chatSessionGenRef.current !== sessionGen) return;

        const history = buildChatHistory(chatMessagesRef.current);
        appendChatMessage({
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role: 'user',
          content: currentQuery,
          timestamp: 'Just now',
        });

        try {
          const res =
            history.length > 0
              ? await chatApi.send(currentQuery, kbId, undefined, history)
              : await chatApi.send(currentQuery, kbId);
          if (chatSessionGenRef.current !== sessionGen) return;
          appendChatMessage({
            id: `${Date.now() + 1}-${Math.random().toString(36).slice(2, 7)}`,
            role: 'bot',
            content: res.data.answer,
            sources: res.data.sources,
            trace_id: res.data.trace_id,
            grounded: res.data.grounded,
            timestamp: 'Just now',
          });
          refreshWorkspace();
        } catch (err: unknown) {
          if (chatSessionGenRef.current !== sessionGen) return;
          const axiosErr = err as { response?: { data?: { detail?: string } } };
          appendChatMessage({
            id: `${Date.now() + 1}-${Math.random().toString(36).slice(2, 7)}`,
            role: 'system',
            content: `Error: ${axiosErr.response?.data?.detail || 'Failed to get answer.'}`,
            retryQuery: currentQuery,
            timestamp: 'Just now',
          });
        }

        if (chatSessionGenRef.current !== sessionGen) return;
        const [nextItem, ...rest] = chatQueueRef.current;
        if (nextItem) {
          chatQueueRef.current = rest;
          setQueuedQueries(rest);
          currentQuery = nextItem.text;
        } else {
          currentQuery = undefined;
        }
      }
    } finally {
      if (chatSessionGenRef.current === sessionGen) {
        sendingChatRef.current = false;
        setSendingChat(false);
      }
    }
  };

  const handleRetryMessage = async (errorMessageId: string, queryText: string) => {
    const current = chatMessagesRef.current;
    const errIdx = current.findIndex((m) => m.id === errorMessageId);
    if (errIdx >= 0) {
      const next = [...current];
      const removeStart =
        errIdx > 0 && current[errIdx - 1].role === 'user' && current[errIdx - 1].content === queryText
          ? errIdx - 1
          : errIdx;
      next.splice(removeStart, errIdx - removeStart + 1);
      replaceChatMessages(next);
    }
    await handleSendMessage(queryText);
  };

  const handleSubmitFeedback = async (
    msgId: string,
    traceId: string,
    rating: 'up' | 'down',
    reasonCode?: 'wrong' | 'incomplete' | 'not_grounded' | 'other',
    comment?: string
  ) => {
    await chatApi.feedback({ trace_id: traceId, rating, reason_code: reasonCode, comment });
    setChatMessages((prev) =>
      prev.map((m) => (m.id === msgId ? { ...m, feedback: { rating, reason_code: reasonCode } } : m))
    );
  };

  // Role-gated sidebar items per NAV-1
  const role = (workspace?.role || 'owner').toLowerCase();
  const isOwnerOrAdmin = role === 'owner' || role === 'admin';
  const canEditKb = role === 'owner' || role === 'admin' || role === 'member';

  const navItems: Array<{
    id: NavSection;
    label: string;
    icon: React.ReactNode;
    visible: boolean;
  }> = [
      { id: 'kbs', label: 'Knowledge Bases', icon: <BookOpen className="w-3.5 h-3.5" />, visible: true },
      { id: 'usage', label: 'Usage', icon: <BarChart3 className="w-3.5 h-3.5" />, visible: true },
      { id: 'members', label: 'Members', icon: <Users className="w-3.5 h-3.5" />, visible: isOwnerOrAdmin },
      { id: 'api', label: 'API & Webhooks', icon: <Webhook className="w-3.5 h-3.5" />, visible: true },
      { id: 'activity', label: 'Activity', icon: <Activity className="w-3.5 h-3.5" />, visible: isOwnerOrAdmin },
      { id: 'support', label: 'Support', icon: <LifeBuoy className="w-3.5 h-3.5" />, visible: true },
      { id: 'settings', label: 'Settings', icon: <Settings className="w-3.5 h-3.5" />, visible: true },
    ];

  const workspaceUrls = workspace?.urls || {
    environment: 'development',
    public_api_url: window.location.origin,
    widget_cdn_url: window.location.origin,
    https_enforced: window.location.protocol === 'https:',
  };

  const isViewingChatTab =
    activeNav === 'kbs' &&
    kbViewMode === 'detail' &&
    Boolean(selectedKb) &&
    kbTab === 'chat';

  const renderChatPanel = (isRightDrawer = false) => (
    <ChatPanel
      kb={selectedKb}
      kbsCount={kbs.length}
      userEmail={user?.email}
      messages={chatMessages}
      sending={sendingChat}
      queuedQueries={queuedQueries}
      onRemoveQueuedQuery={handleRemoveQueuedQuery}
      onSendMessage={handleSendMessage}
      onRetryMessage={handleRetryMessage}
      onResetChat={() => {
        resetChatQueueAndSession();
        replaceChatMessages([
          {
            id: String(Date.now()),
            role: 'bot',
            content: 'Chat refreshed. How can I help you with your documents?',
            timestamp: 'Just now',
          },
        ]);
      }}
      onSubmitFeedback={handleSubmitFeedback}
      onOpenDocumentsErrors={() => {
        if (isRightDrawer && selectedKb) {
          openKbDetail(selectedKb, 'documents');
          setMobileChatOpen(false);
        } else {
          selectKbTab('documents');
        }
      }}
      onCloseMobile={isRightDrawer ? () => setMobileChatOpen(false) : undefined}
    />
  );

  return (
    <div className="flex flex-col lg:flex-row h-screen h-[100dvh] w-full overflow-hidden bg-white dark:bg-[#17171c] text-[#212121] dark:text-[#f2f2f2] font-sans relative transition-colors">
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40 dark:bg-black/65 backdrop-blur-[1px] lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 1. LEFT SIDEBAR                                                   */}
      {/* ================================================================= */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 lg:w-64 flex-shrink-0 bg-[#eeece7] dark:bg-[#111115] border-r border-[#d9d9dd] dark:border-[#2c2c35] flex flex-col min-h-0 overflow-hidden transition-transform duration-300 ease-in-out lg:static lg:z-auto lg:translate-x-0 ${mobileSidebarOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
      >
        {/* Brand Header */}
        <div className="flex-shrink-0 flex items-center justify-between px-4 py-4 border-b border-[#d9d9dd] dark:border-[#2c2c35]">
          <div className="flex items-center gap-2.5 min-w-0">
            <BrandMark className="w-6 h-6 flex-shrink-0" inverted={theme === 'dark'} />
            <span className="font-display text-base font-normal tracking-[-0.02em] text-[#17171c] dark:text-white truncate">
              GlobalChatbot
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <ThemeToggle compact />
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(false)}
              className="p-1 rounded-[4px] text-[#555562] dark:text-[#93939f] hover:text-[#17171c] lg:hidden"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Scrollable Sidebar Body */}
        <div
          data-testid="sidebar-scroll-body"
          className="flex-1 min-h-0 overflow-y-auto pb-4"
        >
          {/* Workspace Name, User Block & Compact Usage Summary */}
          <div className="px-3 py-2.5 mx-3 mt-3 rounded-[8px] bg-white dark:bg-[#1b1b22] border border-[#d9d9dd] dark:border-[#2c2c35] space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#17171c] dark:text-white truncate">
                {workspace?.workspace_name || 'Workspace'}
              </span>
            </div>
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-6 h-6 rounded-full bg-[#003c33] flex items-center justify-center font-medium text-white text-[11px] flex-shrink-0">
                {user?.email ? user.email.charAt(0).toUpperCase() : 'U'}
              </div>
              <p className="text-[11px] text-[#555562] dark:text-[#a8a8b3] truncate">
                {user?.email || 'user@example.com'}
              </p>
            </div>
            {workspace && (
              <button
                type="button"
                onClick={() => navigateToNav('usage')}
                className="w-full pt-1.5 border-t border-[#e5e7eb] dark:border-[#2c2c35] text-left"
              >
                <div className="flex justify-between text-[10px] font-mono text-[#555562] dark:text-[#a8a8b3]">
                  <span>Queries this month</span>
                  <span>{workspace.usage.queries_this_month}</span>
                </div>
              </button>
            )}
          </div>

          {/* NAV-1: Expanded Workspace Sidebar */}
          <nav className="px-3 mt-3 space-y-0.5">
            {navItems
              .filter((item) => item.visible)
              .map((item) => {
                const isActive = activeNav === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => navigateToNav(item.id)}
                    className={`w-full flex items-center gap-2.5 px-3 py-1.5 rounded-[32px] text-xs font-medium transition-colors ${isActive
                        ? 'bg-[#17171c] text-white dark:bg-white dark:text-[#17171c]'
                        : 'text-[#212121] dark:text-[#d9d9dd] hover:bg-black/5 dark:hover:bg-white/10'
                      }`}
                  >
                    {item.icon}
                    <span>{item.label}</span>
                  </button>
                );
              })}
          </nav>

          {/* UX-1 & UX-2: Knowledge Bases Quick Switcher */}
          <div className="px-3 mt-4">
            <div className="flex items-center justify-between px-2.5 mb-2">
              <span className="font-mono text-[11px] uppercase tracking-[0.04em] text-[#555562] dark:text-[#a8a8b3]">
                Knowledge Bases
              </span>
              <button
                type="button"
                onClick={openCreateKbModal}
                className="flex items-center justify-center w-6 h-6 rounded-[30px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-white dark:bg-[#1b1b22] text-[#17171c] dark:text-white hover:border-[#17171c]"
                title="Create knowledge base"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>

            {loadingKbs ? (
              <div className="px-2.5 py-2 text-xs text-[#555562]">Loading...</div>
            ) : kbs.length === 0 ? (
              <div className="px-2.5 py-2 text-xs text-[#555562] dark:text-[#a8a8b3]">
                No knowledge bases yet.
              </div>
            ) : (
              <div className="space-y-1">
                {kbs.map((kb) => {
                  const isSelected = selectedKb?.id === kb.id && activeNav === 'kbs';
                  return (
                    <button
                      key={kb.id}
                      type="button"
                      onClick={() => openKbDetail(kb, 'documents')}
                      className={`w-full flex items-center justify-between px-2.5 py-2 rounded-[8px] text-xs transition-colors ${isSelected
                          ? 'bg-white dark:bg-[#1e1e26] text-[#17171c] dark:text-white border border-[#1863dc] dark:border-white/50 font-medium'
                          : 'text-[#212121] dark:text-[#d9d9dd] border border-transparent hover:bg-white/60 dark:hover:bg-white/5'
                        }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <StatusDot state={kb.state} />
                        <FolderOpen className="w-3.5 h-3.5 flex-shrink-0 text-[#003c33] dark:text-[#edfce9]" />
                        <span className="truncate">{kb.display_name}</span>
                      </div>
                      <EnvironmentBadge environment={kb.environment} compact />
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="flex-shrink-0 p-3 border-t border-[#d9d9dd] dark:border-[#2c2c35]">
          <button
            type="button"
            onClick={logout}
            className="w-full flex items-center gap-2.5 px-3.5 py-2 rounded-[32px] text-xs font-medium text-[#555562] dark:text-[#a8a8b3] hover:text-[#b30000] dark:hover:text-[#ffad9b] hover:bg-[#fff5f5] dark:hover:bg-[#b30000]/15 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Log out</span>
          </button>
        </div>
      </aside>

      {/* ================================================================= */}
      {/* 2. MIDDLE PANEL                                                   */}
      {/* ================================================================= */}
      <section
        className={`flex-1 flex flex-col min-w-0 bg-white dark:bg-[#17171c] p-5 sm:p-8 overflow-y-auto transition-colors ${isViewingChatTab ? '' : 'border-r border-[#d9d9dd] dark:border-[#2c2c35]'
          }`}
      >
        {/* Mobile Top Bar */}
        <div className="lg:hidden flex items-center justify-between pb-4 mb-5 border-b border-[#d9d9dd] dark:border-[#2c2c35] -mx-5 px-5 sm:-mx-8 sm:px-8">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              className="p-1.5 rounded-[4px] border border-[#d9d9dd] dark:border-[#2c2c35]"
              aria-label="Open Navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-sm font-medium truncate">
              {selectedKb?.display_name || 'GlobalChatbot'}
            </span>
          </div>
          {!isViewingChatTab && (
            <button
              type="button"
              onClick={() => setMobileChatOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium"
            >
              <Bot className="w-3.5 h-3.5" />
              <span>Test Chat</span>
            </button>
          )}
        </div>

        {/* Error banner */}
        {error && (
          <div
            role="alert"
            className="mb-5 p-3.5 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000] text-[#b30000] dark:text-[#ffad9b] text-xs flex items-center justify-between"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{error}</span>
            </div>
            <button type="button" onClick={() => setError(null)} aria-label="Dismiss error">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Breadcrumb */}
        <div className="flex items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2 font-mono text-[12px] text-[#555562] dark:text-[#a8a8b3] min-w-0 truncate">
            <button
              type="button"
              onClick={() => navigateToNav('kbs')}
              className="hover:text-[#17171c] dark:hover:text-white"
            >
              Home
            </button>
            <span aria-hidden="true">/</span>
            <button
              type="button"
              onClick={() => navigateToNav('kbs')}
              className="text-[#212121] dark:text-[#d9d9dd] hover:underline truncate"
            >
              {activeNav === 'kbs' ? 'Knowledge Bases' : activeNav.toUpperCase()}
            </button>
            {activeNav === 'kbs' && kbViewMode === 'detail' && selectedKb && (
              <>
                <span aria-hidden="true">/</span>
                <span className="text-[#1863dc] dark:text-[#edfce9] truncate">
                  {selectedKb.display_name}
                </span>
              </>
            )}
          </div>

          {!isViewingChatTab && (
            <button
              type="button"
              onClick={() => setMobileChatOpen(true)}
              className="xl:hidden flex items-center gap-1.5 px-3.5 py-1.5 rounded-[32px] bg-[#17171c] dark:bg-white text-white dark:text-[#17171c] text-xs font-medium flex-shrink-0"
            >
              <Bot className="w-3.5 h-3.5" />
              <span>AI Chat</span>
            </button>
          )}
        </div>

        {/* Compact Onboarding Bar once >= 1 KB exists */}
        {workspace && kbs.length > 0 && (
          <CompactOnboardingBar
            progress={workspace.onboarding_progress}
            onStepAction={(step) => {
              if (step === 'doc_uploaded' && selectedKb) openKbDetail(selectedKb, 'documents');
              if (step === 'chat_tested') setMobileChatOpen(true);
              if (step === 'widget_embedded' && selectedKb) openKbDetail(selectedKb, 'embed');
            }}
          />
        )}

        {/* Main Content Switcher */}
        {activeNav === 'kbs' ? (
          loadingKbs && kbs.length === 0 ? (
            <KBListView
              kbs={kbs}
              loading
              onSelectKb={(kb) => openKbDetail(kb, 'documents')}
              onOpenCreateModal={openCreateKbModal}
              onDeleteKb={handleDeleteKb}
            />
          ) : kbs.length === 0 ? (
            <OnboardingCard
              onCreateKb={openCreateKbModal}
              onUseSampleDoc={handleUseSampleDocument}
              usingSample={usingSample}
            />
          ) : kbViewMode === 'list' || !selectedKb ? (
            <KBListView
              kbs={kbs}
              onSelectKb={(kb) => openKbDetail(kb, 'documents')}
              onOpenCreateModal={openCreateKbModal}
              onDeleteKb={handleDeleteKb}
            />
          ) : (
            <div className="space-y-6">
              {/* KB Detail Header + Tabs */}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3 flex-wrap">
                  <h1 className="font-display text-[32px] font-normal text-[#17171c] dark:text-white leading-[1.15] tracking-[-0.02em]">
                    {selectedKb.display_name}
                  </h1>
                  <EnvironmentBadge environment={selectedKb.environment} />
                  <KBStateBadge kb={selectedKb} kbsCount={kbs.length} />
                </div>
                <span className="font-mono text-xs text-[#555562] dark:text-[#a8a8b3] tabular-nums">
                  {selectedKb.chunk_count} chunks
                </span>
              </div>

              <>
                <div className="flex items-center gap-1.5 border-b border-[#d9d9dd] dark:border-[#2c2c35] pb-3 overflow-x-auto">
                  {(
                    [
                      { id: 'documents', label: 'Documents' },
                      { id: 'chat', label: 'Chat / Test' },
                      { id: 'embed', label: 'Embed' },
                      { id: 'settings', label: 'Settings' },
                    ] as const
                  ).map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => selectKbTab(tab.id)}
                      className={`px-3.5 py-1.5 rounded-[30px] border text-xs font-medium transition-colors whitespace-nowrap ${kbTab === tab.id
                          ? 'bg-[#17171c] text-white border-[#17171c] dark:bg-white dark:text-[#17171c] dark:border-white'
                          : 'bg-white dark:bg-[#1b1b22] text-[#212121] dark:text-[#d9d9dd] border-[#d9d9dd] dark:border-[#2c2c35]'
                        }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {kbTab === 'documents' && (
                  <DocumentsTab
                    kb={selectedKb}
                    kbs={kbs}
                    documents={documents}
                    loadingDocs={loadingDocs}
                    uploading={uploading}
                    uploadState={uploadState}
                    deletingDocId={deletingDocId}
                    retryingDocId={retryingDocId}
                    usingSample={usingSample}
                    onSelectKb={(kb) => openKbDetail(kb, 'documents')}
                    onUploadFiles={handleUploadFiles}
                    onRetryDoc={handleRetryDoc}
                    onDeleteDoc={handleDeleteDoc}
                    onUseSampleDoc={handleUseSampleDocument}
                  />
                )}

                {kbTab === 'chat' && (
                  <div className="h-[560px] rounded-[12px] overflow-hidden border border-[#d9d9dd] dark:border-[#2c2c35]">
                    {renderChatPanel(false)}
                  </div>
                )}

                {kbTab === 'embed' && (
                  <EmbedAndKeysTab
                    kb={selectedKb}
                    canEditKb={canEditKb}
                    userRole={role}
                    kbsCount={kbs.length}
                    widgetKeys={widgetKeys}
                    urls={workspaceUrls}
                    onCreateKey={async (payload) => {
                      const res = await widgetKeyApi.create(selectedKb.id, payload);
                      await Promise.all([fetchWidgetKeys(selectedKb.id), refreshWorkspace()]);
                      return res.data;
                    }}
                    onUpdateKey={async (keyId, payload) => {
                      await widgetKeyApi.update(keyId, payload);
                      await fetchWidgetKeys(selectedKb.id);
                    }}
                    onRotateKey={async (keyId, graceHours) => {
                      const res = await widgetKeyApi.rotate(keyId, graceHours);
                      await fetchWidgetKeys(selectedKb.id);
                      return res.data;
                    }}
                    onRevokeKey={async (keyId) => {
                      await widgetKeyApi.revoke(selectedKb.id, keyId);
                      await fetchWidgetKeys(selectedKb.id);
                    }}
                    onDeleteKey={async (keyId) => {
                      await widgetKeyApi.delete(keyId);
                      await fetchWidgetKeys(selectedKb.id);
                    }}
                  />
                )}

                {kbTab === 'settings' && (
                  <KBSettingsTab
                    key={selectedKb.id}
                    kb={selectedKb}
                    canEditKb={canEditKb}
                    userRole={role}
                    onUpdateKb={async (payload) => {
                      const res = await kbApi.update(selectedKb.id, payload);
                      const updated = res.data;
                      setKbs((prev) =>
                        prev.map((k) => (k.id === updated.id ? { ...k, ...updated } : k))
                      );
                      setSelectedKb((prev) =>
                        prev && prev.id === updated.id ? { ...prev, ...updated } : updated
                      );
                    }}
                    onPromoteToLive={async (targetName) => {
                      const res = await kbApi.promote(selectedKb.id, { target_name: targetName });
                      await Promise.all([fetchKbs(res.data.id), refreshWorkspace()]);
                      openKbDetail(res.data, 'documents');
                    }}
                    onDeleteKb={() => handleDeleteKb(selectedKb)}
                  />
                )}
              </>
            </div>
          )
        ) : activeNav !== 'activity' && !workspace ? (
          <div className="p-8 text-sm text-[#555562] animate-pulse">Loading workspace...</div>
        ) : activeNav === 'usage' && workspace ? (
          <UsageView workspace={workspace} />
        ) : activeNav === 'members' && workspace ? (
          isOwnerOrAdmin ? (
            <MembersView
              workspace={workspace}
              currentUserEmail={user?.email}
              membersData={membersData}
              loadingMembers={loadingMembers}
              onAddMember={async (payload) => {
                const res = await workspaceApi.addMember(payload);
                await fetchMembers();
                return res.data;
              }}
              onUpdateMemberRole={async (memberId, nextRole) => {
                await workspaceApi.updateMemberRole(memberId, nextRole);
                await fetchMembers();
              }}
              onRemoveMember={async (memberId) => {
                await workspaceApi.removeMember(memberId);
                await fetchMembers();
              }}
              onCreateInvite={async (payload) => {
                const res = await workspaceApi.createInvite(payload);
                await fetchMembers();
                return res.data;
              }}
              onRevokeInvite={async (inviteId) => {
                await workspaceApi.revokeInvite(inviteId);
                await fetchMembers();
              }}
            />
          ) : (
            <div role="alert" className="p-4 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/40 text-xs text-[#b30000] dark:text-[#ffad9b]">
              Only workspace owners and admins can manage members.
            </div>
          )
        ) : activeNav === 'api' && workspace ? (
          <ApiWebhooksView workspace={workspace} allKeys={allWorkspaceKeys} />
        ) : activeNav === 'activity' ? (
          isOwnerOrAdmin ? (
            <ActivityView events={activityEvents} feedback={feedbackItems} />
          ) : (
            <div role="alert" className="p-4 rounded-[8px] bg-[#fff5f5] dark:bg-[#b30000]/15 border border-[#b30000]/40 text-xs text-[#b30000] dark:text-[#ffad9b]">
              Only workspace owners and admins can view activity logs.
            </div>
          )
        ) : activeNav === 'support' && workspace ? (
          <SupportView workspace={workspace} kbs={kbs} />
        ) : activeNav === 'settings' && workspace ? (
          <SettingsView
            workspace={workspace}
            canEditWorkspace={isOwnerOrAdmin}
            onUpdateWorkspaceName={async (name) => {
              const res = await workspaceApi.update({ workspace_name: name });
              setWorkspace(res.data);
            }}
          />
        ) : null}
      </section>

      {/* Mobile Chat Backdrop */}
      {!isViewingChatTab && mobileChatOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 backdrop-blur-[1px] xl:hidden"
          onClick={() => setMobileChatOpen(false)}
        />
      )}

      {/* ================================================================= */}
      {/* 3. RIGHT PANEL: LIVE AGENT CONSOLE (hidden when Chat tab is open) */}
      {/* ================================================================= */}
      {!isViewingChatTab && (
        <section
          className={`fixed inset-y-0 right-0 z-50 w-full sm:w-96 xl:w-[400px] flex-shrink-0 border-l border-[#d9d9dd] dark:border-[#2c2c35] transition-transform duration-300 ease-in-out xl:static xl:z-auto xl:translate-x-0 ${mobileChatOpen ? 'translate-x-0' : 'translate-x-full xl:translate-x-0'
            }`}
        >
          {renderChatPanel(true)}
        </section>
      )}

      {/* Create Knowledge Base Modal */}
      <CreateKbModal
        open={showNewKbModal}
        creating={creatingKb}
        error={error}
        onClose={() => setShowNewKbModal(false)}
        onCreate={handleCreateKb}
      />
    </div>
  );
};
