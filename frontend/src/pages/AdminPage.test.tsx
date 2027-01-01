import { describe, it, expect, vi, beforeEach } from 'vitest';
import '@testing-library/jest-dom/vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { ThemeProvider } from '../context/ThemeContext';
import { AdminPage } from '../pages/AdminPage';
import { chatApi, kbApi, uploadApi, widgetKeyApi, workspaceApi } from '../api/client';
import { KnowledgeBase, Workspace } from '../types';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client');
  return {
    ...actual,
    workspaceApi: {
      get: vi.fn(),
      update: vi.fn(),
      activity: vi.fn(),
      feedback: vi.fn(),
      listMembers: vi.fn(),
      addMember: vi.fn(),
      updateMemberRole: vi.fn(),
      removeMember: vi.fn(),
      createInvite: vi.fn(),
      revokeInvite: vi.fn(),
    },
    kbApi: {
      list: vi.fn(),
      get: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
      promote: vi.fn(),
      delete: vi.fn(),
      listDocuments: vi.fn(),
      getDocumentContent: vi.fn(),
      ingestSampleDocument: vi.fn(),
      retryDocument: vi.fn(),
      deleteDocumentById: vi.fn(),
      deleteDocument: vi.fn(),
    },
    widgetKeyApi: {
      listAll: vi.fn(),
      list: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
      rotate: vi.fn(),
      revoke: vi.fn(),
      delete: vi.fn(),
    },
    uploadApi: {
      upload: vi.fn(),
    },
    chatApi: {
      send: vi.fn(),
      feedback: vi.fn(),
    },
  };
});

const mockWorkspace: Workspace = {
  id: 'user-1',
  workspace_name: 'Test Workspace',
  owner_email: 'test@example.com',
  role: 'owner',
  onboarding_progress: {
    kb_created: false,
    doc_uploaded: false,
    chat_tested: false,
    widget_embedded: false,
  },
  usage: {
    kbs_used: 0,
    test_kbs_count: 0,
    live_kbs_count: 0,
    documents_count: 0,
    chunks_count: 0,
    storage_bytes: 0,
    storage_limit_bytes: 500 * 1024 * 1024,
    queries_this_month: 0,
    test_widget_queries_this_month: 0,
  },
  urls: {
    environment: 'production',
    public_api_url: 'https://api.example.com',
    widget_cdn_url: 'https://cdn.example.com',
    https_enforced: true,
  },
};

function renderAdmin() {
  return render(
    <ThemeProvider>
      <AdminPage />
    </ThemeProvider>
  );
}

describe('AdminPage P0/P1 invariants', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.replaceState(null, '', '/');
    vi.mocked(workspaceApi.get).mockResolvedValue({ data: mockWorkspace } as never);
    vi.mocked(workspaceApi.listMembers).mockResolvedValue({
      data: {
        members: [
          {
            id: 'user-1',
            email: 'test@example.com',
            role: 'owner',
            is_owner: true,
            created_at: new Date().toISOString(),
          },
        ],
        invites: [],
      },
    } as never);
    vi.mocked(kbApi.listDocuments).mockResolvedValue({ data: [] } as never);
    vi.mocked(widgetKeyApi.list).mockResolvedValue({ data: [] } as never);
    vi.mocked(widgetKeyApi.listAll).mockResolvedValue({ data: [] } as never);
  });

  it('shows table skeleton while knowledge bases are loading and replaces it with rows', async () => {
    let resolveKbs!: (val: unknown) => void;
    vi.mocked(kbApi.list).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveKbs = resolve;
        }) as never
    );

    renderAdmin();

    const skeletonBody = screen.getByTestId('kb-table-skeleton');
    expect(skeletonBody).toBeInTheDocument();
    expect(skeletonBody.querySelectorAll('tr')).toHaveLength(3);
    expect(skeletonBody.closest('[aria-busy="true"]')).not.toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent('Loading knowledge bases...');
    expect(screen.getByRole('columnheader', { name: 'Knowledge Base' })).toBeInTheDocument();

    resolveKbs({
      data: [
        {
          id: 'kb-loaded',
          display_name: 'Demo',
          environment: 'test',
          state: 'ready',
          vectors_count: 2,
          chunk_count: 2,
          document_count: 1,
          indexed_document_count: 1,
          failed_document_count: 0,
          indexing_document_count: 0,
          created_at: new Date().toISOString(),
        },
      ],
    });

    await waitFor(() => {
      expect(screen.queryByTestId('kb-table-skeleton')).not.toBeInTheDocument();
      expect(screen.getAllByText('Demo').length).toBeGreaterThan(0);
    });
  });

  it('FR-1, FR-2, FR-3, FR-4: zero-KB state hides upload/embed, disables chat, and shows onboarding card', async () => {
    vi.mocked(kbApi.list).mockResolvedValue({ data: [] } as never);

    renderAdmin();

    await waitFor(() => {
      expect(screen.getByText('Welcome to GlobalChatbot')).toBeInTheDocument();
    });

    // No upload dropzone, no placeholders, no "RAG Active"
    expect(screen.queryByText(/Click to upload or drag and drop/i)).not.toBeInTheDocument();
    expect(document.body.textContent).not.toContain('YOUR_KB_ID');
    expect(document.body.textContent).not.toContain('generate_a_key_first');
    expect(document.body.textContent).not.toContain('RAG Active');

    // Chat badge shows "No knowledge base" and textarea is disabled
    expect(screen.getByText('No knowledge base')).toBeInTheDocument();
    const chatTextarea = screen.getByPlaceholderText(/Create a knowledge base to start chatting/i);
    expect(chatTextarea).toBeDisabled();
  });

  it('FR-2, FR-3, FR-7, KEY-1: empty KB disables chat & hides snippet; ready KB enables chat and generates key once', async () => {
    const emptyKb: KnowledgeBase = {
      id: 'kb-empty',
      display_name: 'Support Docs',
      environment: 'test',
      state: 'empty',
      vectors_count: 0,
      chunk_count: 0,
      document_count: 0,
      indexed_document_count: 0,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    const readyKb: KnowledgeBase = {
      ...emptyKb,
      id: 'kb-ready',
      display_name: 'Prod Docs',
      environment: 'live',
      state: 'ready',
      vectors_count: 12,
      chunk_count: 12,
      document_count: 1,
      indexed_document_count: 1,
    };

    vi.mocked(kbApi.list).mockResolvedValue({ data: [emptyKb, readyKb] } as never);

    renderAdmin();

    await waitFor(() => {
      expect(screen.getAllByText('Support Docs').length).toBeGreaterThan(0);
    });

    // Open empty KB -> chat disabled ("No documents indexed"), embed tab hides snippet
    fireEvent.click(screen.getAllByText('Support Docs')[0]);

    await waitFor(() => {
      expect(screen.getAllByText('No documents indexed').length).toBeGreaterThan(0);
    });
    expect(screen.getByPlaceholderText(/Upload a document to start chatting/i)).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Embed' }));
    expect(screen.getByText(/Embed snippet unavailable/i)).toBeInTheDocument();

    // Switch to ready KB -> chat enabled and Generate widget key button shown
    fireEvent.click(screen.getAllByText('Prod Docs')[0]);

    await waitFor(() => {
      expect(screen.getAllByText('Ready · 1 document').length).toBeGreaterThan(0);
    });
    expect(screen.getByPlaceholderText(/Ask a question about your documents/i)).not.toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Embed' }));
    const genBtn = screen.getByRole('button', { name: /Generate widget key/i });
    expect(genBtn).toBeInTheDocument();

    vi.mocked(widgetKeyApi.create).mockResolvedValue({
      data: {
        id: 'key-1',
        kb_id: 'kb-ready',
        environment: 'live',
        key_prefix: 'wk_live_abcd1234',
        raw_key: 'wk_live_abcd1234_secret_token_value',
        label: 'Prod Docs (live)',
        scopes: ['query:read'],
        allowed_origins: null,
        rate_limit: 60,
        monthly_query_cap: null,
        expires_at: null,
        created_at: new Date().toISOString(),
      },
    } as never);

    fireEvent.click(genBtn);

    await waitFor(() => {
      expect(screen.getByText('Copy your widget key')).toBeInTheDocument();
      expect(screen.getByText('wk_live_abcd1234_secret_token_value')).toBeInTheDocument();
    });
  });

  it('shows live percentage loading via upload stream without polling GET /documents', async () => {
    const emptyKb: KnowledgeBase = {
      id: 'kb-upload',
      display_name: 'Upload KB',
      environment: 'test',
      state: 'empty',
      vectors_count: 0,
      chunk_count: 0,
      document_count: 0,
      indexed_document_count: 0,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [emptyKb] } as never);

    let resolveUpload!: (val: unknown) => void;
    let emitStage!: (evt: {
      type: 'progress';
      document_id: string;
      stage: string;
      status: string;
      progress: number;
    }) => void;
    vi.mocked(uploadApi.upload).mockImplementation((_file, _kbId, onProgress, onStage) => {
      onProgress?.(60); // 60% transfer -> 15% overall
      if (onStage) emitStage = onStage as typeof emitStage;
      return new Promise((resolve) => {
        resolveUpload = resolve;
      }) as never;
    });

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Upload KB').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('Upload KB')[0]);

    await waitFor(() => {
      expect(kbApi.listDocuments).toHaveBeenCalledTimes(1);
    });

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const testFile = new File(['hello world'], 'guide.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [testFile] } });

    await waitFor(() => {
      expect(screen.getByText('15%')).toBeInTheDocument();
      expect(screen.getByText(/Uploading · 15%/i)).toBeInTheDocument();
    });

    // Server streams embedding/upsert progress directly without polling GET /documents
    emitStage({
      type: 'progress',
      document_id: 'doc-1',
      stage: 'embedding',
      status: 'Uploading vectors',
      progress: 94,
    });

    await waitFor(() => {
      expect(screen.getByText('94%')).toBeInTheDocument();
      expect(screen.getAllByText(/Uploading vectors/i).length).toBeGreaterThanOrEqual(2);
    });

    // Still ZERO extra polling calls while uploading!
    expect(kbApi.listDocuments).toHaveBeenCalledTimes(1);

    resolveUpload({
      data: {
        document_id: 'doc-1',
        kb_id: 'kb-upload',
        file: 'guide.txt',
        chunks: 2,
        status: 'success',
        stage: 'indexed',
      },
    });

    await waitFor(() => {
      expect(kbApi.listDocuments).toHaveBeenCalledTimes(2);
    });
  });

  it('persists workspace section and KB tab in URL across page refreshes', async () => {
    const kbReady: KnowledgeBase = {
      id: 'kb-ready',
      display_name: 'Prod Docs',
      environment: 'live',
      state: 'ready',
      vectors_count: 12,
      chunk_count: 12,
      document_count: 1,
      indexed_document_count: 1,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [kbReady] } as never);

    // 1. Navigating updates the URL query string
    const view1 = renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Prod Docs').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Usage' }));
    expect(window.location.search).toBe('?nav=usage');
    view1.unmount();

    // 2. Refreshing on ?nav=usage opens Usage directly (not Knowledge Bases)
    const view2 = renderAdmin();
    await waitFor(() => {
      expect(screen.getByText('Workspace metering across queries, storage, and knowledge bases.')).toBeInTheDocument();
    });
    view2.unmount();

    // 3. Refreshing on ?kb=kb-ready&tab=embed restores that KB and Embed tab
    window.history.replaceState(null, '', '/?kb=kb-ready&tab=embed');
    renderAdmin();
    await waitFor(() => {
      expect(screen.getByText(/Generate a scoped widget key to get your embed snippet/i)).toBeInTheDocument();
    });
  });

  it('renders only a single chat box when switching to the Chat / Test tab', async () => {
    const readyKb: KnowledgeBase = {
      id: 'kb-chat-single',
      display_name: 'Prod Docs',
      environment: 'live',
      state: 'ready',
      vectors_count: 10,
      chunk_count: 10,
      document_count: 1,
      indexed_document_count: 1,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [readyKb] } as never);

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Prod Docs').length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getAllByText('Prod Docs')[0]);
    fireEvent.click(screen.getByRole('button', { name: 'Chat / Test' }));

    await waitFor(() => {
      expect(screen.getAllByPlaceholderText(/Ask a question about your documents/i)).toHaveLength(1);
    });
  });

  it('switches ChatPanel surface classes between light mode and dark mode', async () => {
    window.localStorage.setItem('gcb_theme', 'light');
    vi.mocked(kbApi.list).mockResolvedValue({ data: [] } as never);

    renderAdmin();
    const panel = await screen.findByTestId('chat-panel');
    expect(panel.className).toContain('bg-[#f7f6f2]');
    expect(panel.className).toContain('dark:bg-[#111115]');
    expect(document.documentElement.classList.contains('dark')).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: /Switch to dark mode/i }));
    expect(document.documentElement.classList.contains('dark')).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: /Switch to light mode/i }));
    expect(document.documentElement.classList.contains('dark')).toBe(false);
  });

  it('keeps sidebar nav inside a dedicated scroll container', async () => {
    vi.mocked(workspaceApi.get).mockResolvedValue({
      data: mockWorkspace,
    } as never);
    vi.mocked(kbApi.list).mockResolvedValue({ data: [] } as never);

    renderAdmin();

    const scrollBody = await screen.findByTestId('sidebar-scroll-body');
    expect(scrollBody.className).toContain('overflow-y-auto');
    expect(scrollBody).toContainElement(screen.getByRole('button', { name: 'Settings' }));
    expect(scrollBody).not.toContainElement(screen.getByRole('button', { name: /Log out/i }));
  });

  it('manages workspace members via direct creation and invite links', async () => {
    vi.mocked(kbApi.list).mockResolvedValue({ data: [] } as never);
    vi.mocked(workspaceApi.addMember).mockResolvedValue({
      data: {
        id: 'user-2',
        email: 'newmember@example.com',
        role: 'member',
        is_owner: false,
        created_at: new Date().toISOString(),
      },
    } as never);
    vi.mocked(workspaceApi.createInvite).mockResolvedValue({
      data: {
        id: 'inv-1',
        email: 'invited@example.com',
        role: 'admin',
        invite_url: 'http://localhost:8001/app/register?invite=tok123',
        expires_at: new Date().toISOString(),
        created_at: new Date().toISOString(),
      },
    } as never);

    renderAdmin();

    await waitFor(() => {
      expect(screen.getByText('Welcome to GlobalChatbot')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Members' }));

    await waitFor(() => {
      expect(workspaceApi.listMembers).toHaveBeenCalled();
      expect(screen.getByText('Add team member')).toBeInTheDocument();
    });

    // Owner row renders
    expect(screen.getByText('test@example.com')).toBeInTheDocument();

    // Direct member creation
    fireEvent.change(screen.getByPlaceholderText('teammate@company.com'), {
      target: { value: 'newmember@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('Min 8 characters'), {
      target: { value: 'Password123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add member' }));

    await waitFor(() => {
      expect(workspaceApi.addMember).toHaveBeenCalledWith({
        email: 'newmember@example.com',
        password: 'Password123!',
        role: 'member',
      });
    });

    // Switch to invite link mode and create invite
    fireEvent.click(screen.getByRole('button', { name: 'Invite link' }));
    fireEvent.change(screen.getByPlaceholderText('teammate@company.com'), {
      target: { value: 'invited@example.com' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Generate invite link' }));

    await waitFor(() => {
      expect(workspaceApi.createInvite).toHaveBeenCalledWith({
        email: 'invited@example.com',
        role: 'member',
      });
    });
  });

  it('shows permission message instead of throwing console errors when viewer clicks Save settings', async () => {
    const viewerWorkspace: Workspace = { ...mockWorkspace, role: 'viewer' };
    const sampleKb: KnowledgeBase = {
      id: 'kb-viewer',
      display_name: 'Telyrx',
      environment: 'live',
      state: 'ready',
      vectors_count: 10,
      chunk_count: 10,
      document_count: 1,
      indexed_document_count: 1,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(workspaceApi.get).mockResolvedValue({ data: viewerWorkspace } as never);
    vi.mocked(kbApi.list).mockResolvedValue({ data: [sampleKb] } as never);

    renderAdmin();

    await waitFor(() => {
      expect(screen.getAllByText('Telyrx').length).toBeGreaterThan(0);
    });

    // Open KB detail, then switch to its Settings tab
    fireEvent.click(screen.getAllByText('Telyrx')[0]);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Embed' })).toBeInTheDocument();
    });

    const settingsTabs = screen.getAllByRole('button', { name: 'Settings' });
    fireEvent.click(settingsTabs[settingsTabs.length - 1]);

    await waitFor(() => {
      expect(screen.getByText(/General & Retrieval Settings/i)).toBeInTheDocument();
    });

    // Click Save settings as viewer: shows clear permission alert without hitting kbApi.update
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        "You don't have permission to update knowledge base settings (your role is 'viewer')."
      );
    });
    expect(kbApi.update).not.toHaveBeenCalled();

    // Switch to Embed tab and click Generate widget key & Create widget key as viewer
    fireEvent.click(screen.getByRole('button', { name: 'Embed' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Generate widget key/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Generate widget key/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        "You don't have permission to manage widget keys (your role is 'viewer')."
      );
    });

    fireEvent.click(screen.getByRole('button', { name: /Create widget key/i }));
    expect(screen.queryByPlaceholderText('e.g. Marketing Site')).not.toBeInTheDocument();
    expect(widgetKeyApi.create).not.toHaveBeenCalled();
  });

  it('raises a support ticket in Support tab and sends a reply via modal', async () => {
    const ticketSummary = {
      id: 'tk-1',
      ticket_number: 'TKT-202612-AB12CD',
      subject: 'Need help with webhook retries',
      category: 'technical',
      priority: 'high',
      status: 'open',
      created_by_email: 'test@example.com',
      kb_id: null,
      trace_id: 'tr_99',
      assigned_staff_email: 'sup@example.com',
      message_count: 1,
      last_reply_at: new Date().toISOString(),
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    const ticketDetail = {
      ...ticketSummary,
      messages: [
        {
          id: 'msg-1',
          author_type: 'customer',
          author_email: 'test@example.com',
          author_name: 'test',
          body: 'Webhook failed with timeout.',
          created_at: new Date().toISOString(),
        },
      ],
    };

    const listTicketsMock = vi
      .fn()
      .mockResolvedValueOnce({ data: { items: [] } })
      .mockResolvedValue({ data: { items: [ticketSummary] } });
    const createTicketMock = vi.fn().mockResolvedValue({ data: ticketDetail });
    const getTicketMock = vi.fn().mockResolvedValue({ data: ticketDetail });
    const replyTicketMock = vi.fn().mockResolvedValue({
      data: {
        ...ticketDetail,
        message_count: 2,
        messages: [
          ...ticketDetail.messages,
          {
            id: 'msg-2',
            author_type: 'customer',
            author_email: 'test@example.com',
            author_name: 'test',
            body: 'Attached trace details.',
            created_at: new Date().toISOString(),
          },
        ],
      },
    });
    const updateTicketStatusMock = vi.fn().mockResolvedValue({
      data: { ...ticketDetail, status: 'closed' },
    });

    Object.assign(workspaceApi, {
      listTickets: listTicketsMock,
      createTicket: createTicketMock,
      getTicket: getTicketMock,
      replyTicket: replyTicketMock,
      updateTicketStatus: updateTicketStatusMock,
    });
    vi.mocked(kbApi.list).mockResolvedValue({ data: [] } as never);

    renderAdmin();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Support' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Support' }));

    await waitFor(() => {
      expect(screen.getByText('No support tickets yet')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Raise Ticket/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Subject/i), {
      target: { value: 'Need help with webhook retries' },
    });
    fireEvent.change(screen.getByLabelText(/Priority/i), { target: { value: 'high' } });
    fireEvent.change(screen.getByLabelText(/Trace \/ Request ID/i), { target: { value: 'tr_99' } });
    fireEvent.change(screen.getByLabelText(/Description/i), {
      target: { value: 'Webhook failed with timeout.' },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Submit Ticket' }));

    await waitFor(() => {
      expect(createTicketMock).toHaveBeenCalledWith({
        subject: 'Need help with webhook retries',
        message: 'Webhook failed with timeout.',
        category: 'technical',
        priority: 'high',
        kb_id: undefined,
        trace_id: 'tr_99',
      });
    });

    await waitFor(() => {
      expect(screen.getByTestId('ticket-row-TKT-202612-AB12CD')).toBeInTheDocument();
      expect(screen.getByText('Webhook failed with timeout.')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Reply in thread/i), {
      target: { value: 'Attached trace details.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send Reply' }));

    await waitFor(() => {
      expect(replyTicketMock).toHaveBeenCalledWith('tk-1', 'Attached trace details.');
      expect(screen.getByText('Attached trace details.')).toBeInTheDocument();
    });
  });

  it('queues follow-up questions while a chat response is in flight and drains them strictly FIFO', async () => {
    const readyKb: KnowledgeBase = {
      id: 'kb-queue',
      display_name: 'Queue KB',
      environment: 'live',
      state: 'ready',
      vectors_count: 10,
      chunk_count: 10,
      document_count: 1,
      indexed_document_count: 1,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [readyKb] } as never);

    const pending: Array<(val: unknown) => void> = [];
    vi.mocked(chatApi.send).mockImplementation(
      () =>
        new Promise((resolve) => {
          pending.push(resolve);
        }) as never
    );

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Queue KB').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('Queue KB')[0]);

    const input = await screen.findByPlaceholderText(/Ask a question about your documents/i);
    expect(input).not.toBeDisabled();

    // Send first question (stays in flight)
    fireEvent.change(input, { target: { value: 'First question' } });
    fireEvent.submit(input.closest('form')!);

    await waitFor(() => {
      expect(chatApi.send).toHaveBeenCalledTimes(1);
    });
    expect(chatApi.send).toHaveBeenNthCalledWith(1, 'First question', 'kb-queue');

    // Ask two more questions while first is still processing
    const queuedInput = screen.getByPlaceholderText(/Ask a follow-up \(will be queued\)/i);
    fireEvent.change(queuedInput, { target: { value: 'Second question' } });
    fireEvent.submit(queuedInput.closest('form')!);

    fireEvent.change(queuedInput, { target: { value: 'Third question (remove me)' } });
    fireEvent.submit(queuedInput.closest('form')!);

    fireEvent.change(queuedInput, { target: { value: 'Fourth question' } });
    fireEvent.submit(queuedInput.closest('form')!);

    // Still only 1 in-flight request; 3 stored in queue
    expect(chatApi.send).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('chat-queue')).toBeInTheDocument();
    expect(screen.getAllByTestId('chat-queue-item')).toHaveLength(3);
    expect(screen.getByText('Queued (3)')).toBeInTheDocument();

    // Remove the middle queued item before it sends
    fireEvent.click(screen.getByRole('button', { name: 'Remove queued question: Third question (remove me)' }));
    expect(screen.getAllByTestId('chat-queue-item')).toHaveLength(2);

    // Resolve first answer -> Second question sends automatically with Q1 + A1 history
    pending[0]({
      data: {
        answer: 'First answer',
        sources: [],
        query: 'First question',
        kb_id: 'kb-queue',
        trace_id: 'tr_1',
        grounded: true,
      },
    });

    await waitFor(() => {
      expect(chatApi.send).toHaveBeenCalledTimes(2);
    });
    expect(chatApi.send).toHaveBeenNthCalledWith(2, 'Second question', 'kb-queue', undefined, [
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'First answer' },
    ]);
    expect(screen.getAllByTestId('chat-queue-item')).toHaveLength(1);

    // Resolve second answer -> Fourth question sends (Third was removed)
    pending[1]({
      data: {
        answer: 'Second answer',
        sources: [],
        query: 'Second question',
        kb_id: 'kb-queue',
        trace_id: 'tr_2',
        grounded: true,
      },
    });

    await waitFor(() => {
      expect(chatApi.send).toHaveBeenCalledTimes(3);
    });
    expect(chatApi.send).toHaveBeenNthCalledWith(3, 'Fourth question', 'kb-queue', undefined, [
      { role: 'user', content: 'First question' },
      { role: 'assistant', content: 'First answer' },
      { role: 'user', content: 'Second question' },
      { role: 'assistant', content: 'Second answer' },
    ]);

    // Resolve final answer -> queue disappears cleanly
    pending[2]({
      data: {
        answer: 'Fourth answer',
        sources: [],
        query: 'Fourth question',
        kb_id: 'kb-queue',
        trace_id: 'tr_4',
        grounded: true,
      },
    });

    await waitFor(() => {
      expect(screen.queryByTestId('chat-queue')).not.toBeInTheDocument();
      expect(screen.getByText('Fourth answer')).toBeInTheDocument();
    });
  });

  it('clears queued chat questions when resetting chat and ignores stale in-flight replies', async () => {
    const readyKb: KnowledgeBase = {
      id: 'kb-reset',
      display_name: 'Reset KB',
      environment: 'live',
      state: 'ready',
      vectors_count: 5,
      chunk_count: 5,
      document_count: 1,
      indexed_document_count: 1,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [readyKb] } as never);

    let resolveFirst!: (val: unknown) => void;
    vi.mocked(chatApi.send).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveFirst = resolve;
        }) as never
    );

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Reset KB').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('Reset KB')[0]);

    const input = await screen.findByPlaceholderText(/Ask a question about your documents/i);
    fireEvent.change(input, { target: { value: 'Old Q1' } });
    fireEvent.submit(input.closest('form')!);
    fireEvent.change(input, { target: { value: 'Old Q2 queued' } });
    fireEvent.submit(input.closest('form')!);

    await waitFor(() => {
      expect(screen.getByTestId('chat-queue')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTitle('New Chat'));
    expect(screen.queryByTestId('chat-queue')).not.toBeInTheDocument();

    // Resolving stale request must NOT append its answer or trigger Old Q2
    resolveFirst({
      data: {
        answer: 'Stale answer',
        sources: [],
        query: 'Old Q1',
        kb_id: 'kb-reset',
        trace_id: 'tr_stale',
        grounded: true,
      },
    });

    await waitFor(() => {
      expect(screen.getByText('Chat refreshed. How can I help you with your documents?')).toBeInTheDocument();
    });
    expect(screen.queryByText('Stale answer')).not.toBeInTheDocument();
    expect(chatApi.send).toHaveBeenCalledTimes(1);
  });

  it('drops z-50 stacking on desktop docked panels so Ingestion Details drawer is not occluded', async () => {
    const failedKb: KnowledgeBase = {
      id: 'kb-failed',
      display_name: 'telyrex-test',
      environment: 'test',
      state: 'degraded',
      vectors_count: 10,
      chunk_count: 10,
      document_count: 1,
      indexed_document_count: 0,
      failed_document_count: 1,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [failedKb] } as never);
    vi.mocked(kbApi.listDocuments).mockResolvedValue({
      data: [
        {
          id: 'doc-fail-1',
          filename: 'labs_test_data.csv',
          stage: 'failed',
          chunks: 0,
          size_bytes: 612 * 1024,
          error_code: 'embedding_error',
          error_message: 'Failed to process the file.',
          request_id: 'req_123',
          uploaded_by_email: 'dev@example.com',
          created_at: new Date().toISOString(),
        },
      ],
    } as never);

    const { container } = renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('telyrex-test').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('telyrex-test')[0]);

    const detailsBtn = await screen.findByRole('button', { name: 'Details' });
    fireEvent.click(detailsBtn);

    const heading = await screen.findByRole('heading', { name: 'Ingestion Details' });
    const drawerOverlay = heading.closest('.fixed.inset-0.z-50');
    expect(drawerOverlay).toBeInTheDocument();

    const sidebar = container.querySelector('aside');
    expect(sidebar).toHaveClass('lg:static', 'lg:z-auto');

    const chatPanel = screen.getByTestId('chat-panel').closest('section');
    expect(chatPanel).toHaveClass('xl:static', 'xl:z-auto');
  });

  it('disables upload dropzone and shows limit reached when KB hits max_documents', async () => {
    const fullKb: KnowledgeBase = {
      id: 'kb-full',
      display_name: 'FullKB',
      environment: 'test',
      state: 'ready',
      vectors_count: 6,
      chunk_count: 6,
      document_count: 3,
      quota_document_count: 3,
      max_documents: 3,
      indexed_document_count: 3,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [fullKb] } as never);
    vi.mocked(kbApi.listDocuments).mockResolvedValue({
      data: [1, 2, 3].map((i) => ({
        id: `doc-${i}`,
        kb_id: 'kb-full',
        filename: `doc${i}.txt`,
        status: 'Indexed',
        stage: 'indexed',
        progress: 100,
        chunks: 2,
        size: '1 KB',
        size_bytes: 1024,
        is_sample: false,
        added: 'Today',
      })),
    } as never);

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('FullKB').length).toBeGreaterThan(0);
    });
    expect(screen.getByText('3 / 3')).toBeInTheDocument();

    fireEvent.click(screen.getAllByText('FullKB')[0]);
    expect(await screen.findByText('Document limit reached (3 / 3)')).toBeInTheDocument();
    const dropzone = screen.getByText('Document limit reached (3 / 3)').closest('[aria-disabled="true"]');
    expect(dropzone).toBeInTheDocument();
  });

  it('shows friendly limit reached status notice instead of raw 403 error on upload response', async () => {
    const staleKb: KnowledgeBase = {
      id: 'kb-stale',
      display_name: 'StaleKB',
      environment: 'live',
      state: 'ready',
      vectors_count: 10,
      chunk_count: 10,
      document_count: 2,
      quota_document_count: 2,
      max_documents: 3,
      indexed_document_count: 2,
      failed_document_count: 0,
      indexing_document_count: 0,
      created_at: new Date().toISOString(),
    };
    vi.mocked(kbApi.list).mockResolvedValue({ data: [staleKb] } as never);
    vi.mocked(kbApi.listDocuments).mockResolvedValue({ data: [] } as never);
    vi.mocked(uploadApi.upload).mockRejectedValue({
      message: 'Request failed with status code 403',
      response: {
        status: 403,
        data: JSON.stringify({
          detail:
            'Document limit reached (3 documents per knowledge base). Delete an existing document or contact your administrator to increase the limit.',
        }),
      },
    });

    const { container } = renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('StaleKB').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('StaleKB')[0]);

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['hello'], 'extra.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [file] } });

    const notice = await screen.findByRole('status');
    expect(notice).toHaveTextContent('Document limit reached (3 documents per knowledge base).');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/Request failed with status code 403/i)).not.toBeInTheDocument();
  });

  it('does not poll GET /documents or GET /kbs when a document is in an active stage', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const stuckKb: KnowledgeBase = {
        id: 'kb-stuck',
        display_name: 'StuckKB',
        environment: 'live',
        state: 'indexing',
        vectors_count: 0,
        chunk_count: 0,
        document_count: 1,
        indexed_document_count: 0,
        failed_document_count: 0,
        indexing_document_count: 1,
        created_at: new Date().toISOString(),
      };
      vi.mocked(kbApi.list).mockResolvedValue({ data: [stuckKb] } as never);
      vi.mocked(kbApi.listDocuments).mockResolvedValue({
        data: [
          {
            id: 'doc-stuck-1',
            kb_id: 'kb-stuck',
            filename: 'stuck.csv',
            status: 'Embedding',
            stage: 'embedding',
            progress: 50,
            chunks: 0,
            size: '10 KB',
            size_bytes: 10240,
            is_sample: false,
            added: 'Today',
          },
        ],
      } as never);

      renderAdmin();
      await waitFor(() => {
        expect(screen.getAllByText('StuckKB').length).toBeGreaterThan(0);
      });
      fireEvent.click(screen.getAllByText('StuckKB')[0]);

      await waitFor(() => {
        expect(kbApi.listDocuments).toHaveBeenCalledTimes(1);
      });
      const initialListCalls = vi.mocked(kbApi.list).mock.calls.length;

      await vi.advanceTimersByTimeAsync(10000);

      expect(kbApi.listDocuments).toHaveBeenCalledTimes(1);
      expect(kbApi.list).toHaveBeenCalledTimes(initialListCalls);
    } finally {
      vi.useRealTimers();
    }
  });
});
