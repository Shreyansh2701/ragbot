import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import {
  KnowledgeBase,
  WidgetKey,
  WidgetKeyCreated,
  UploadResult,
  User,
  DocItem,
} from '../types';

const LEGACY_TOKEN_STORAGE_KEY = 'gcb_access_token';
const AUTH_CHANNEL_NAME = 'gcb_auth_channel';

// Clean up any legacy access token previously persisted in localStorage
try {
  localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
} catch {
  // Ignore if storage is unavailable
}

// Keep access token in JS memory only; persistence across reloads relies on the HttpOnly gcb_refresh cookie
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
  withCredentials: true, // Send cookies for /auth/refresh
});

// Request interceptor: attach Bearer token if present
api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken && config.headers) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

// Single-flight refresh lock shared by startup hydration and 401 retries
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

// --- API Helpers ---

export const authApi = {
  register: (email: string, password: string) =>
    api.post<{ access_token: string }>('/auth/register', { email, password }),
  login: (email: string, password: string) =>
    api.post<{ access_token: string }>('/auth/login', { email, password }),
  logout: () => api.post('/auth/logout'),
  me: () => api.get<User>('/auth/me'),
};

export const kbApi = {
  list: () => api.get<KnowledgeBase[]>('/knowledge-bases'),
  create: (display_name: string) =>
    api.post<KnowledgeBase>('/knowledge-bases', { display_name }),
  delete: (id: string) => api.delete(`/knowledge-bases/${id}`),
  listDocuments: (kbId: string, signal?: AbortSignal) =>
    api.get<DocItem[]>(`/knowledge-bases/${kbId}/documents`, { signal }),
  deleteDocument: (kbId: string, filename: string) =>
    api.delete(`/knowledge-bases/${kbId}/documents/${encodeURIComponent(filename)}`),
};

export const widgetKeyApi = {
  list: (kbId: string, signal?: AbortSignal) =>
    api.get<WidgetKey[]>(`/knowledge-bases/${kbId}/widget-keys`, { signal }),
  create: (kbId: string, label?: string, allowed_origins?: string[]) =>
    api.post<WidgetKeyCreated>(`/knowledge-bases/${kbId}/widget-keys`, {
      label,
      allowed_origins,
    }),
  revoke: (kbId: string, keyId: string) =>
    api.post(`/knowledge-bases/${kbId}/widget-keys/${keyId}/revoke`),
};

export const uploadApi = {
  upload: (file: File, kbId: string) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('kb_id', kbId);
    return api.post<UploadResult>('/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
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
        file: string;
        type: string;
        location: Record<string, unknown>;
        relevance_score: number;
      }>;
      query: string;
      kb_id?: string;
    }>('/chat', {
      query,
      kb_id: kbId,
      source_filter,
      ...(history && history.length > 0 ? { history } : {}),
    }),
};

