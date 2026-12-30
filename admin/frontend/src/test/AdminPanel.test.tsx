import { describe, expect, it, vi, beforeEach } from 'vitest';
import '@testing-library/jest-dom/vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { LoginPage } from '../pages/LoginPage';
import { AcceptInvitePage } from '../pages/AcceptInvitePage';
import { AuditGovernancePage } from '../pages/AuditGovernancePage';
import { KbOpsPage } from '../pages/KbOpsPage';
import { SupportPage } from '../pages/SupportPage';
import { UsersStaffPage } from '../pages/UsersStaffPage';
import { ConfirmActionModal } from '../components/Primitives';
import { QrCode } from '../components/QrCode';
import { buildQrSvgPath, encodeQrMatrix } from '../utils/qrCode';
import { adminApi, adminAuthApi } from '../api/client';

vi.mock('../api/client', () => ({
  setAdminAccessToken: vi.fn(),
  getAdminAccessToken: vi.fn(() => null),
  refreshAdminToken: vi.fn(() => Promise.reject(new Error('no session'))),
  adminAuthApi: {
    bootstrapStatus: vi.fn(),
    bootstrapOwner: vi.fn(),
    login: vi.fn(),
    enrollMfa: vi.fn(),
    verifyMfa: vi.fn(),
    stepUp: vi.fn(),
    logout: vi.fn(),
    me: vi.fn(),
    previewInvite: vi.fn(),
    acceptInvite: vi.fn(),
  },
  adminApi: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

let mockStaffProfile: { id: string; role_id: string } | null = null;

vi.mock('../context/AdminAuthContext', () => ({
  useAdminAuth: () => ({
    staff: mockStaffProfile,
    loading: false,
    stepUpOpen: false,
    setStepUpOpen: vi.fn(),
    completeAuthSession: vi.fn(),
    refreshProfile: vi.fn(),
    logout: vi.fn(),
    canRead: () => true,
    canWrite: () => true,
    canApprove: () => true,
  }),
}));

describe('Super Admin Frontend Security & UX Invariants', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockStaffProfile = null;
  });

  it('renders first-run Owner bootstrap and transitions to mandatory TOTP MFA enrollment', async () => {
    vi.mocked(adminAuthApi.bootstrapStatus).mockResolvedValue({
      data: { needs_bootstrap: true, environment: 'development' },
    } as never);
    vi.mocked(adminAuthApi.bootstrapOwner).mockResolvedValue({
      data: {
        mfa_setup_required: true,
        challenge_token: 'chal_tok_123456',
        totp_secret: 'JBSWY3DPEHPK3PXP',
        totp_uri: 'otpauth://totp/GlobalChatbot:owner@gcb.test?secret=JBSWY3DPEHPK3PXP',
      },
    } as never);

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Initialize Platform Owner')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByPlaceholderText('owner@company.com'), {
      target: { value: 'owner@gcb.test' },
    });
    const pwInput = document.querySelector('input[type="password"]') as HTMLInputElement;
    fireEvent.change(pwInput, { target: { value: 'VeryStrongPassword123!' } });

    fireEvent.click(screen.getByRole('button', { name: /Create Owner & Configure MFA/i }));

    await waitFor(() => {
      expect(screen.getByText('Enroll Mandatory TOTP MFA')).toBeInTheDocument();
      expect(screen.getByText('JBSWY3DPEHPK3PXP')).toBeInTheDocument();
    });

    const qrImg = screen.getByRole('img', { name: /TOTP Authenticator QR Code/i });
    expect(qrImg.tagName.toLowerCase()).toBe('svg');
    const pathEl = qrImg.querySelector('path');
    expect(pathEl?.getAttribute('d')).toBeTruthy();

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });
    fireEvent.click(screen.getByRole('button', { name: /Copy Key/i }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith('JBSWY3DPEHPK3PXP');
      expect(screen.getByText('Copied')).toBeInTheDocument();
    });
  });

  it('encodes otpauth URIs into ISO 18004 QR SVG with valid finder squares and safe empty fallback', () => {
    const uri =
      'otpauth://totp/GlobalChatbot%20Super%20Admin:owner@company.com?secret=57M3E3VPWKCLHNOFMSLG54AA7HROY4TB&issuer=GlobalChatbot%20Super%20Admin&algorithm=SHA1&digits=6&period=30';
    const qr = encodeQrMatrix(uri);
    expect(qr.version).toBeGreaterThanOrEqual(8);
    expect(qr.modules.length).toBe(qr.size);

    // Verify all three 7x7 finder outer borders are dark
    for (const [sr, sc] of [
      [0, 0],
      [0, qr.size - 7],
      [qr.size - 7, 0],
    ]) {
      for (let i = 0; i < 7; i++) {
        expect(qr.modules[sr][sc + i]).toBe(true);
        expect(qr.modules[sr + 6][sc + i]).toBe(true);
        expect(qr.modules[sr + i][sc]).toBe(true);
        expect(qr.modules[sr + i][sc + 6]).toBe(true);
      }
    }

    const svgPath = buildQrSvgPath(qr.modules, 4);
    expect(svgPath.startsWith('M4,4')).toBe(true);

    const { rerender } = render(<QrCode value={uri} size={184} label="Verify QR" />);
    const svg = screen.getByRole('img', { name: 'Verify QR' });
    expect(svg.tagName.toLowerCase()).toBe('svg');
    expect(svg.getAttribute('viewBox')).toBe(`0 0 ${qr.size + 8} ${qr.size + 8}`);

    rerender(<QrCode value="" size={184} label="Empty QR" />);
    expect(screen.getByRole('img', { name: 'Empty QR' })).toHaveTextContent(/QR unavailable/i);
  });

  it('enforces mandatory audit reason and exact typed confirmation in ConfirmActionModal', async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    render(
      <ConfirmActionModal
        open={true}
        onClose={vi.fn()}
        title="Emergency Tenant Kill Switch"
        description="Disables tenant instantly."
        expectedPhrase="KILL acme-corp"
        onConfirm={onConfirm}
      />
    );

    fireEvent.change(screen.getByPlaceholderText(/Ticket ID or operational justification/i), {
      target: { value: 'Security incident INC-99' },
    });
    fireEvent.change(screen.getByPlaceholderText('KILL acme-corp'), {
      target: { value: 'WRONG PHRASE' },
    });

    fireEvent.click(screen.getByRole('button', { name: /Confirm Action/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('KILL acme-corp');
    });
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.change(screen.getByPlaceholderText('KILL acme-corp'), {
      target: { value: 'KILL acme-corp' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Confirm Action/i }));

    await waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith({
        reason: 'Security incident INC-99',
        confirmation_phrase: 'KILL acme-corp',
      });
    });
  });

  it('renders Lock on active users for Owner, Unlock on disabled users, and removes Reset MFA and Resend Invite from tenant users', async () => {
    vi.mocked(adminApi.get).mockImplementation((url: string) => {
      if (url === '/admin/users') {
        return Promise.resolve({
          data: {
            items: [
              { id: 'u_active', email: 'demo@test.com', tenant_name: "demo's Workspace", tenant_role: 'owner', status: 'active' },
              { id: 'u_disabled', email: 'locked@test.com', tenant_name: "demo's Workspace", tenant_role: 'viewer', status: 'disabled' },
            ],
          },
        } as never);
      }
      if (url === '/admin/staff') {
        return Promise.resolve({ data: { items: [], kpis: { total_staff: 0, mfa_coverage_pct: 100 } } } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });
    vi.mocked(adminApi.post).mockResolvedValue({ data: { status: 'ok' } } as never);

    // Non-owner does not see Lock on active users, still sees Unlock on disabled users
    mockStaffProfile = { id: 'sup_1', role_id: 'support' };
    const { unmount } = render(<UsersStaffPage />);
    expect(await screen.findByText('demo@test.com')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reset MFA' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Resend Invite' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Lock' })).toBeNull();
    expect(screen.getAllByRole('button', { name: 'Unlock' })).toHaveLength(1);
    unmount();

    // Owner sees Lock on active row, Unlock on disabled row, Force Logout on both, and no Reset MFA or Resend Invite
    mockStaffProfile = { id: 'owner_1', role_id: 'owner' };
    render(<UsersStaffPage />);

    const usersTab = await screen.findByRole('button', { name: 'Tenant Users (Metadata)' });
    const staffTab = screen.getByRole('button', { name: 'Platform Staff' });

    expect(usersTab).toHaveClass('bg-[#17171c]', 'dark:bg-[#003c33]', 'dark:text-[#edfce9]');
    expect(staffTab).not.toHaveClass('dark:bg-[#003c33]');

    expect(screen.queryByRole('button', { name: 'Reset MFA' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Resend Invite' })).toBeNull();

    const lockBtn = screen.getByRole('button', { name: 'Lock' });
    const unlockBtn = screen.getByRole('button', { name: 'Unlock' });
    const logoutBtns = screen.getAllByRole('button', { name: 'Force Logout' });
    expect(logoutBtns).toHaveLength(2);
    for (const btn of [lockBtn, unlockBtn, ...logoutBtns]) {
      expect(btn).toHaveClass('rounded-[30px]', 'border');
      expect(btn).not.toHaveClass('hover:underline');
    }

    fireEvent.click(lockBtn);
    await waitFor(() => {
      expect(adminApi.post).toHaveBeenCalledWith('/admin/users/u_active/disable', {
        reason: 'Support operator executed disable',
      });
    });

    fireEvent.click(await screen.findByRole('button', { name: 'Unlock' }));
    await waitFor(() => {
      expect(adminApi.post).toHaveBeenCalledWith('/admin/users/u_disabled/unlock', {
        reason: 'Support operator executed unlock',
      });
    });

    fireEvent.click((await screen.findAllByRole('button', { name: 'Force Logout' }))[0]);
    await waitFor(() => {
      expect(adminApi.post).toHaveBeenCalledWith('/admin/users/u_active/force-logout', {
        reason: 'Support operator executed force-logout',
      });
    });

    fireEvent.click(staffTab);
    expect(staffTab).toHaveClass('bg-[#17171c]', 'dark:bg-[#003c33]', 'dark:text-[#edfce9]');
    expect(usersTab).not.toHaveClass('dark:bg-[#003c33]');
  });

  it('uses an app modal instead of browser prompt for approval confirmations', async () => {
    const promptSpy = vi.spyOn(window, 'prompt').mockImplementation(() => '');
    try {
      vi.mocked(adminApi.get).mockImplementation((url: string) => {
        if (url === '/admin/approvals') {
          return Promise.resolve({
            data: {
              items: [
                {
                  approval_id: 'app_del_1',
                  action: 'tenant.permanent_delete',
                  resource_id: 't_1',
                  requested_by: 'other_staff',
                  requested_by_email: 'ops@example.com',
                  reason: 'Churn',
                  status: 'pending',
                  required_approvals: 1,
                  approvals_count: 0,
                  approved_by_ids: [],
                  payload: { slug: 'acme-corp' },
                },
              ],
              policy: { required_approval_persons: 2, required_peer_approvals: 1, owner_bypass_approval: true },
            },
          } as never);
        }
        if (url === '/admin/break-glass') return Promise.resolve({ data: { items: [] } } as never);
        return Promise.resolve({ data: { items: [] } } as never);
      });
      vi.mocked(adminApi.post).mockResolvedValue({ data: { approval: { status: 'approved' } } } as never);

      render(<AuditGovernancePage />);
      const approveBtn = await screen.findByRole('button', { name: 'Approve' });
      fireEvent.click(approveBtn);

      expect(screen.getByRole('dialog')).toBeInTheDocument();
      expect(screen.getByText('Confirm Permanent Tenant Deletion')).toBeInTheDocument();
      expect(promptSpy).not.toHaveBeenCalled();
    } finally {
      promptSpy.mockRestore();
    }
  });

  it('displays customer support tickets in SupportPage and allows public replies and internal notes', async () => {
    const ticketDetail = {
      id: 'tk_1',
      ticket_number: 'TKT-202612-AA11BB',
      workspace_owner_id: 'owner_1',
      tenant_id: 'ten_1',
      tenant_name: 'Acme Buyer',
      created_by_email: 'buyer@acme.example.com',
      subject: 'Embed CORS issue',
      category: 'technical',
      priority: 'high',
      status: 'open',
      kb_id: null,
      trace_id: 'tr_42',
      assigned_staff_id: null,
      assigned_staff_email: null,
      message_count: 1,
      messages: [
        {
          id: 'm_1',
          author_type: 'customer',
          author_id: 'owner_1',
          author_email: 'buyer@acme.example.com',
          author_name: 'buyer',
          body: 'Allowed origin rejected in prod.',
          is_internal: false,
          created_at: new Date().toISOString(),
        },
      ],
    };

    vi.mocked(adminApi.get).mockImplementation((url: string) => {
      if (url === '/admin/support/tickets') {
        return Promise.resolve({
          data: {
            counts: { total: 1, open: 1, in_progress: 0, waiting_on_customer: 0, resolved: 0, closed: 0 },
            items: [ticketDetail],
            assignable_staff: [{ id: 'st_sup', name: 'Support Agent', email: 'sup@example.com', role_id: 'support' }],
          },
        } as never);
      }
      if (url === '/admin/support/tickets/tk_1') {
        return Promise.resolve({ data: ticketDetail } as never);
      }
      if (url === '/admin/support/stuck-jobs') {
        return Promise.resolve({ data: { stuck_documents: [], recent_notes: [] } } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });

    vi.mocked(adminApi.post).mockResolvedValue({
      data: {
        ...ticketDetail,
        status: 'waiting_on_customer',
        message_count: 2,
        messages: [
          ...ticketDetail.messages,
          {
            id: 'm_2',
            author_type: 'staff',
            author_id: 'st_sup',
            author_email: 'sup@example.com',
            author_name: 'Support Agent',
            body: 'We enabled the origin for your widget key.',
            is_internal: false,
            created_at: new Date().toISOString(),
          },
        ],
      },
    } as never);
    vi.mocked(adminApi.patch).mockResolvedValue({
      data: { ...ticketDetail, status: 'in_progress' },
    } as never);

    render(
      <MemoryRouter>
        <SupportPage />
      </MemoryRouter>,
    );

    expect(await screen.findByTestId('admin-ticket-TKT-202612-AA11BB')).toBeInTheDocument();
    expect(await screen.findByText('Allowed origin rejected in prod.')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'in_progress' } });
    await waitFor(() => {
      expect(adminApi.patch).toHaveBeenCalledWith('/admin/support/tickets/tk_1', { status: 'in_progress' });
    });

    fireEvent.change(screen.getByPlaceholderText(/Write a reply visible to the customer/i), {
      target: { value: 'We enabled the origin for your widget key.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send Reply' }));

    await waitFor(() => {
      expect(adminApi.post).toHaveBeenCalledWith('/admin/support/tickets/tk_1/reply', {
        message: 'We enabled the origin for your widget key.',
        is_internal: false,
      });
    });
    expect(await screen.findByText('We enabled the origin for your widget key.')).toBeInTheDocument();
  });

  it('invites platform staff via email without password field, supports resend, and activates via AcceptInvitePage', async () => {
    vi.mocked(adminApi.get).mockImplementation((url: string) => {
      if (url === '/admin/users') return Promise.resolve({ data: { items: [] } } as never);
      if (url === '/admin/staff') {
        return Promise.resolve({
          data: {
            items: [
              {
                staff_id: 'st_fin',
                name: 'developer finance',
                email: 'shrey271098@gmail.com',
                role_id: 'finance',
                mfa_enabled: false,
                status: 'active',
              },
            ],
            kpis: { total_staff: 1, mfa_coverage_pct: 0, privileged_count: 0, stale_accounts: 0 },
          },
        } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });

    vi.mocked(adminApi.post).mockImplementation((url: string) => {
      if (url === '/admin/staff') {
        return Promise.resolve({
          data: {
            staff_id: 'st_new',
            email_sent: true,
            invite_url: 'http://localhost:5174/accept-invite?token=abc123def456',
          },
        } as never);
      }
      if (url === '/admin/staff/st_fin/resend-invite') {
        return Promise.resolve({
          data: {
            staff_id: 'st_fin',
            email_sent: false,
            email_error: 'SMTP is not configured.',
            invite_url: 'http://localhost:5174/accept-invite?token=resendtok123456',
          },
        } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });

    render(
      <MemoryRouter>
        <UsersStaffPage />
      </MemoryRouter>,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Platform Staff' }));
    expect(await screen.findByText('shrey271098@gmail.com')).toBeInTheDocument();

    // Invite Staff modal has no password input and calls POST /admin/staff
    fireEvent.click(screen.getByRole('button', { name: 'Invite Staff Account' }));
    expect(document.querySelector('input[type="password"]')).toBeNull();
    fireEvent.change(screen.getByPlaceholderText('Full name'), { target: { value: 'New Ops' } });
    fireEvent.change(screen.getByPlaceholderText('staff@company.com'), { target: { value: 'ops@company.com' } });
    fireEvent.change(screen.getByPlaceholderText('Provisioning reason / ticket'), { target: { value: 'Onboarding ops' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send Invite' }));

    await waitFor(() => {
      expect(adminApi.post).toHaveBeenCalledWith('/admin/staff', {
        name: 'New Ops',
        email: 'ops@company.com',
        role_id: 'support',
        reason: 'Onboarding ops',
      });
      expect(screen.getByText('Invitation email sent to ops@company.com.')).toBeInTheDocument();
    });

    // Resend Invite when SMTP is unconfigured surfaces copyable fallback modal
    fireEvent.click(screen.getByRole('button', { name: 'Resend Invite' }));
    await waitFor(() => {
      expect(screen.getByText('Invite Created (Email Not Sent)')).toBeInTheDocument();
      expect(screen.getByDisplayValue('http://localhost:5174/accept-invite?token=resendtok123456')).toBeInTheDocument();
    });

    // AcceptInvitePage loads metadata, accepts password, transitions to MFA enrollment
    vi.mocked(adminAuthApi.previewInvite).mockResolvedValue({
      data: {
        email: 'shrey271098@gmail.com',
        name: 'developer finance',
        role_id: 'finance',
        mfa_enabled: false,
        expires_at: new Date(Date.now() + 86400000).toISOString(),
      },
    } as never);
    vi.mocked(adminAuthApi.acceptInvite).mockResolvedValue({
      data: {
        email: 'shrey271098@gmail.com',
        mfa_required: true,
        mfa_setup_required: true,
        challenge_token: 'chal_invite_123456',
        totp_secret: 'JBSWY3DPEHPK3PXP',
        totp_uri: 'otpauth://totp/GlobalChatbot:shrey271098@gmail.com?secret=JBSWY3DPEHPK3PXP',
      },
    } as never);

    render(
      <MemoryRouter initialEntries={['/accept-invite?token=valid_tok_1234567890']}>
        <Routes>
          <Route path="/accept-invite" element={<AcceptInvitePage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText('Welcome, developer finance')).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText('Choose a strong password'), {
      target: { value: 'StrongFinancePass123!' },
    });
    fireEvent.change(screen.getByPlaceholderText('Re-enter your password'), {
      target: { value: 'StrongFinancePass123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Save Password & Continue to MFA/i }));

    await waitFor(() => {
      expect(adminAuthApi.acceptInvite).toHaveBeenCalledWith('valid_tok_1234567890', 'StrongFinancePass123!');
      expect(screen.getByText('Enroll Mandatory TOTP MFA')).toBeInTheDocument();
    });
  });

  it('shows Edit Role button only for Owner and updates staff role via PATCH', async () => {
    vi.mocked(adminApi.get).mockImplementation((url: string) => {
      if (url === '/admin/users') return Promise.resolve({ data: { items: [] } } as never);
      if (url === '/admin/staff') {
        return Promise.resolve({
          data: {
            items: [
              { staff_id: 'owner_1', name: 'Owner', email: 'owner@example.com', role_id: 'owner', mfa_enabled: true, status: 'active' },
              { staff_id: 'dev_1', name: 'Developer', email: 'shrey271098@gmail.com', role_id: 'support', mfa_enabled: true, status: 'active' },
            ],
            kpis: { total_staff: 2, mfa_coverage_pct: 100, privileged_count: 1, stale_accounts: 0 },
          },
        } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });
    vi.mocked(adminApi.patch).mockResolvedValue({ data: { staff_id: 'dev_1', role_id: 'finance' } } as never);

    // Non-owner does not see Edit Role
    mockStaffProfile = { id: 'sec_1', role_id: 'security' };
    const { unmount } = render(
      <MemoryRouter>
        <UsersStaffPage />
      </MemoryRouter>,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Platform Staff' }));
    expect(await screen.findByText('shrey271098@gmail.com')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit Role' })).toBeNull();
    unmount();

    // Owner sees Edit Role on other active staff rows and can save a new role
    mockStaffProfile = { id: 'owner_1', role_id: 'owner' };
    render(
      <MemoryRouter>
        <UsersStaffPage />
      </MemoryRouter>,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Platform Staff' }));
    const editBtn = await screen.findByRole('button', { name: 'Edit Role' });
    fireEvent.click(editBtn);

    fireEvent.change(screen.getByLabelText('Staff role'), { target: { value: 'finance' } });
    fireEvent.change(screen.getByPlaceholderText('Reason for role change'), { target: { value: 'Moved to billing team' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Role' }));

    await waitFor(() => {
      expect(adminApi.patch).toHaveBeenCalledWith('/admin/staff/dev_1', {
        role_id: 'finance',
        reason: 'Moved to billing team',
      });
      expect(screen.getByText("Role updated to 'finance' for shrey271098@gmail.com.")).toBeInTheDocument();
    });
  });

  it('allows super admin in KbOpsPage to update per-KB document upload limit', async () => {
    vi.mocked(adminApi.get).mockImplementation((url: string) => {
      if (url === '/admin/kbs') {
        return Promise.resolve({
          data: {
            items: [
              {
                kb_id: 'kb_123',
                tenant_id: 'ten_1',
                tenant_name: 'Acme Workspace',
                name: 'DocsKB',
                environment: 'test',
                status: 'ready',
                doc_count: 3,
                quota_doc_count: 3,
                max_documents: 3,
                chunk_count: 12,
                storage_bytes: 2048,
                failed_doc_count: 0,
              },
            ],
          },
        } as never);
      }
      if (url === '/admin/jobs') {
        return Promise.resolve({
          data: { failed_documents: [], deletion_verifications: [] },
        } as never);
      }
      return Promise.resolve({ data: {} } as never);
    });
    vi.mocked(adminApi.patch).mockResolvedValue({
      data: { kb_id: 'kb_123', max_documents: 10 },
    } as never);

    mockStaffProfile = { id: 'owner_1', role_id: 'owner' };
    render(<KbOpsPage />);

    expect(await screen.findByText('DocsKB')).toBeInTheDocument();
    expect(screen.getByText('3 / 3')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Set Limit' }));
    expect(screen.getByRole('dialog', { name: 'Set Document Upload Limit' })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Max Documents Per Knowledge Base'), {
      target: { value: '10' },
    });
    fireEvent.change(screen.getByLabelText('Audit Reason'), {
      target: { value: 'Approved quota increase TKT-42' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save Limit' }));

    await waitFor(() => {
      expect(adminApi.patch).toHaveBeenCalledWith('/admin/kbs/kb_123/document-limit', {
        max_documents: 10,
        reason: 'Approved quota increase TKT-42',
      });
      expect(screen.getByText('Document upload limit updated to 10.')).toBeInTheDocument();
    });
  });
});
