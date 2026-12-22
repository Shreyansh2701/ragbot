import { describe, it, expect, vi, beforeEach } from 'vitest';
import '@testing-library/jest-dom/vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { ThemeProvider } from '../context/ThemeContext';
import { AdminPage } from '../pages/AdminPage';
import { kbApi, uploadApi, widgetKeyApi, workspaceApi } from '../api/client';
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

  it('shows live percentage loading while uploading a document', async () => {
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
    vi.mocked(uploadApi.upload).mockImplementation((_file, _kbId, onProgress) => {
      onProgress?.(58); // 58% transfer -> 20% overall
      return new Promise((resolve) => {
        resolveUpload = resolve;
      }) as never;
    });

    renderAdmin();
    await waitFor(() => {
      expect(screen.getAllByText('Upload KB').length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText('Upload KB')[0]);

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const testFile = new File(['hello world'], 'guide.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [testFile] } });

    await waitFor(() => {
      expect(screen.getByText('20%')).toBeInTheDocument();
      expect(screen.getByText(/Uploading · 20%/i)).toBeInTheDocument();
    });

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
});
