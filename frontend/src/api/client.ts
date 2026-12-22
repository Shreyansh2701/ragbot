import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import {
  ActivityEvent,
  CreateSupportTicketPayload,
  DocItem,
  DocumentContentResponse,
  FeedbackItem,
  InvitePreview,
  KBEnvironment,
  KnowledgeBase,
  SupportTicketDetail,
  SupportTicketsListResponse,
  UploadResult,
  User,
  UserRole,
  WidgetKey,
  WidgetKeyCreated,
  Workspace,
  WorkspaceInvite,
  WorkspaceMember,
  WorkspaceMembersResponse,
} from '../types';

const LEGACY_TOKEN_STORAGE_KEY = 'gcb_access_token';
const AUTH_CHANNEL_NAME = 'gcb_auth_channel';

try {
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
} catch {
  // Ignore if storage is unavailable
}

let accessToken: string | null = null;

const authChannel =
  typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel(AUTH_CHANNEL_NAME) : null;

export const setAccessToken = (
  token: string | null,
  options: { broadcast?: boolean } = { broadcast: true }
) => {
  accessToken = token;
  if (options.broadcast) {
    try {
      authChannel?.postMessage(token ? { type: 'token', token } : { type: 'logout' });
    } catch {
      // Ignore closed or unsupported channel errors
    }
  }
};

export const getAccessToken = () => accessToken;

if (authChannel) {
  authChannel.onmessage = (event: MessageEvent<{ type?: string; token?: string }>) => {
    const data = event.data;
    if (!data?.type) return;
    if (data.type === 'token' && data.token) {
      setAccessToken(data.token, { broadcast: false });
      window.dispatchEvent(new CustomEvent('gcb_auth_synced', { detail: data.token }));
    } else if (data.type === 'logout') {
      setAccessToken(null, { broadcast: false });
      window.dispatchEvent(new Event('gcb_auth_expired'));
    }
  };
}

export const api = axios.create({
  baseURL: '',
  withCredentials: true,
});

api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken && config.headers) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

let refreshPromise: Promise<string> | null = null;

export const refreshAccessToken = async (): Promise<string> => {
  if (!refreshPromise) {
    refreshPromise = axios
      .post<{ access_token: string }>(
        '/auth/refresh',
        {},
        { withCredentials: true }
      )
      .then((res) => {
        const newToken = res.data.access_token;
        setAccessToken(newToken);
        return newToken;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
};

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & {
      _retry?: boolean;
    };

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes('/auth/login') &&
      !originalRequest.url?.includes('/auth/register') &&
      !originalRequest.url?.includes('/auth/refresh')
    ) {
      originalRequest._retry = true;

      try {
        const newToken = await refreshAccessToken();
        if (originalRequest.headers) {
          originalRequest.headers.Authorization = `Bearer ${newToken}`;
        }
        return api(originalRequest);
      } catch (refreshErr) {
        setAccessToken(null);
        window.dispatchEvent(new Event('gcb_auth_expired'));
        return Promise.reject(refreshErr);
      }
    }

    return Promise.reject(error);
  }
);

export const authApi = {
  getInvite: (token: string) => api.get<InvitePreview>(`/auth/invite/${encodeURIComponent(token)}`),
  register: (email: string, password: string, workspace_name?: string, invite_token?: string) =>
    api.post<{ access_token: string }>('/auth/register', {
      email,
      password,
      workspace_name,
      invite_token,
    }),
  login: (email: string, password: string) =>
    api.post<{ access_token: string }>('/auth/login', { email, password }),
  logout: () => api.post('/auth/logout'),
  me: () => api.get<User>('/auth/me'),
};

export const workspaceApi = {
  get: () => api.get<Workspace>('/workspace'),
  update: (payload: { workspace_name?: string; onboarding_progress?: Record<string, boolean> }) =>
    api.patch<Workspace>('/workspace', payload),
  activity: () => api.get<ActivityEvent[]>('/workspace/activity'),
  feedback: () => api.get<FeedbackItem[]>('/workspace/feedback'),
  listMembers: () => api.get<WorkspaceMembersResponse>('/workspace/members'),
  addMember: (payload: { email: string; password: string; role: UserRole }) =>
    api.post<WorkspaceMember>('/workspace/members', payload),
  updateMemberRole: (memberId: string, role: UserRole) =>
    api.patch<WorkspaceMember>(`/workspace/members/${memberId}`, { role }),
  removeMember: (memberId: string) =>
    api.delete(`/workspace/members/${memberId}`),
  createInvite: (payload: { email: string; role: UserRole }) =>
    api.post<WorkspaceInvite>('/workspace/invites', payload),
  revokeInvite: (inviteId: string) =>
    api.delete(`/workspace/invites/${inviteId}`),
  listTickets: () => api.get<SupportTicketsListResponse>('/workspace/tickets'),
  getTicket: (ticketId: string) => api.get<SupportTicketDetail>(`/workspace/tickets/${ticketId}`),
  createTicket: (payload: CreateSupportTicketPayload) =>
    api.post<SupportTicketDetail>('/workspace/tickets', payload),
  replyTicket: (ticketId: string, message: string) =>
    api.post<SupportTicketDetail>(`/workspace/tickets/${ticketId}/messages`, { message }),
  updateTicketStatus: (ticketId: string, status: 'open' | 'closed') =>
    api.patch<SupportTicketDetail>(`/workspace/tickets/${ticketId}`, { status }),
};

export const kbApi = {
  list: () => api.get<KnowledgeBase[]>('/kbs'),
  get: (kbId: string) => api.get<KnowledgeBase>(`/kbs/${kbId}`),
  create: (display_name: string, environment: KBEnvironment = 'test') =>
    api.post<KnowledgeBase>('/kbs', { display_name, environment }),
  update: (kbId: string, payload: { display_name?: string; pipeline_settings?: Record<string, unknown> }) =>
    api.patch<KnowledgeBase>(`/kbs/${kbId}`, payload),
  promote: (kbId: string, payload?: { target_kb_id?: string; target_name?: string }) =>
    api.post<KnowledgeBase>(`/kbs/${kbId}/promote`, payload || {}),
  delete: (id: string) => api.delete(`/kbs/${id}`),
  listDocuments: (kbId: string, signal?: AbortSignal) =>
    api.get<DocItem[]>(`/kbs/${kbId}/documents`, { signal }),
  getDocumentContent: (kbId: string, filename: string) =>
    api.get<DocumentContentResponse>(`/kbs/${kbId}/documents/content`, {
      params: { filename },
    }),
  ingestSampleDocument: (kbId: string) =>
    api.post<UploadResult>(`/kbs/${kbId}/sample-document`),
  retryDocument: (docId: string) =>
    api.post<UploadResult>(`/documents/${docId}/retry`),
  deleteDocumentById: (docId: string) =>
    api.delete(`/documents/${docId}`),
  deleteDocument: (kbId: string, filename: string) =>
    api.delete(`/kbs/${kbId}/documents/${encodeURIComponent(filename)}`),
};

export const widgetKeyApi = {
  listAll: () => api.get<WidgetKey[]>('/widget-keys'),
  list: (kbId: string, signal?: AbortSignal) =>
    api.get<WidgetKey[]>(`/kbs/${kbId}/widget-keys`, { signal }),
  create: (
    kbId: string,
    payload: {
      label?: string;
      allowed_origins?: string[];
      rate_limit?: number;
      monthly_query_cap?: number | null;
      expires_at?: string | null;
    }
  ) => api.post<WidgetKeyCreated>(`/kbs/${kbId}/widget-keys`, payload),
  update: (
    keyId: string,
    payload: {
      label?: string;
      allowed_origins?: string[] | null;
      rate_limit?: number;
      monthly_query_cap?: number | null;
      expires_at?: string | null;
    }
  ) => api.patch<WidgetKey>(`/widget-keys/${keyId}`, payload),
  rotate: (keyId: string, grace_hours = 24) =>
    api.post<WidgetKeyCreated>(`/widget-keys/${keyId}/rotate`, { grace_hours }),
  revoke: (kbId: string, keyId: string) =>
    api.post(`/kbs/${kbId}/widget-keys/${keyId}/revoke`),
  delete: (keyId: string) =>
    api.delete(`/widget-keys/${keyId}`),
};

export const uploadApi = {
  upload: (
    file: File,
    kbId: string,
    onUploadProgress?: (percent: number) => void
  ) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post<UploadResult>(`/kbs/${kbId}/documents`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (evt) => {
        if (!onUploadProgress) return;
        const total = evt.total || file.size || 0;
        if (total > 0) {
          const pct = Math.min(100, Math.max(0, Math.round((evt.loaded / total) * 100)));
          onUploadProgress(pct);
        }
      },
    });
  },
};

export interface ChatHistoryTurn {
  role: 'user' | 'assistant';
  content: string;
}

export const chatApi = {
  send: (
    query: string,
    kbId?: string,
    source_filter?: string,
    history?: ChatHistoryTurn[]
  ) =>
    api.post<{
      answer: string;
      sources: Array<{
        chunk_id?: string;
        file: string;
        type: string;
        location: Record<string, unknown>;
        relevance_score: number;
        excerpt?: string;
      }>;
      query: string;
      kb_id?: string;
      trace_id?: string;
      grounded?: boolean;
    }>('/chat', {
      query,
      kb_id: kbId,
      source_filter,
      ...(history && history.length > 0 ? { history } : {}),
    }),
  feedback: (payload: {
    trace_id: string;
    rating: 'up' | 'down';
    reason_code?: 'wrong' | 'incomplete' | 'not_grounded' | 'other';
    comment?: string;
  }) => api.post('/feedback', payload),
};
