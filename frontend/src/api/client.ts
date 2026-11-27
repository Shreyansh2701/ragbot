import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import {
  KnowledgeBase,
  WidgetKey,
  WidgetKeyCreated,
  UploadResult,
  User,
  DocItem,
} from '../types';

let accessToken: string | null = localStorage.getItem('gcb_access_token');

export const setAccessToken = (token: string | null) => {
  accessToken = token;
  if (token) {
    localStorage.setItem('gcb_access_token', token);
  } else {
    localStorage.removeItem('gcb_access_token');
  }
};

export const getAccessToken = () => accessToken;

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

// Response interceptor: refresh token on 401
let isRefreshing = false;
let failedQueue: Array<{
  resolve: (value?: unknown) => void;
  reject: (reason?: unknown) => void;
}> = [];

const processQueue = (error: unknown, token: string | null = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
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
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            if (originalRequest.headers) {
              originalRequest.headers.Authorization = `Bearer ${token}`;
            }
            return api(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const res = await axios.post<{ access_token: string }>(
          '/auth/refresh',
          {},
          { withCredentials: true }
        );
        const newToken = res.data.access_token;
        setAccessToken(newToken);
        processQueue(null, newToken);
        if (originalRequest.headers) {
          originalRequest.headers.Authorization = `Bearer ${newToken}`;
        }
        return api(originalRequest);
      } catch (refreshErr) {
        processQueue(refreshErr, null);
        setAccessToken(null);
        window.dispatchEvent(new Event('gcb_auth_expired'));
        return Promise.reject(refreshErr);
      } finally {
        isRefreshing = false;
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
  listDocuments: (kbId: string) =>
    api.get<DocItem[]>(`/knowledge-bases/${kbId}/documents`),
  deleteDocument: (kbId: string, filename: string) =>
    api.delete(`/knowledge-bases/${kbId}/documents/${encodeURIComponent(filename)}`),
};

export const widgetKeyApi = {
  list: (kbId: string) =>
    api.get<WidgetKey[]>(`/knowledge-bases/${kbId}/widget-keys`),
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

export const chatApi = {
  send: (query: string, kbId?: string, source_filter?: string) =>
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
    }>('/chat', { query, kb_id: kbId, source_filter }),
};

