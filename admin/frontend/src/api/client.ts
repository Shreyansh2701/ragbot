import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import { StaffProfile } from '../types';

let adminAccessToken: string | null = null;

export const setAdminAccessToken = (token: string | null) => {
  adminAccessToken = token;
};

export const getAdminAccessToken = () => adminAccessToken;

export const adminApi = axios.create({
  baseURL: '',
  withCredentials: true,
});

adminApi.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (adminAccessToken && config.headers) {
    config.headers.Authorization = `Bearer ${adminAccessToken}`;
  }
  return config;
});

let refreshPromise: Promise<string> | null = null;

export const refreshAdminToken = async (): Promise<string> => {
  if (!refreshPromise) {
    refreshPromise = axios
      .post<{ access_token: string }>('/admin/auth/refresh', {}, { withCredentials: true })
      .then((res) => {
        const tok = res.data.access_token;
        setAdminAccessToken(tok);
        return tok;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
};

adminApi.interceptors.response.use(
  (res) => res,
  async (error: AxiosError) => {
    const original = error.config as InternalAxiosRequestConfig & { _retry?: boolean };
    if (
      error.response?.status === 401 &&
      original &&
      !original._retry &&
      !original.url?.includes('/admin/auth/login') &&
      !original.url?.includes('/admin/auth/mfa') &&
      !original.url?.includes('/admin/auth/refresh') &&
      !original.url?.includes('/admin/auth/bootstrap') &&
      !original.url?.includes('/admin/auth/forgot-password') &&
      !original.url?.includes('/admin/auth/reset-password')
    ) {
      original._retry = true;
      try {
        const tok = await refreshAdminToken();
        if (original.headers) {
          original.headers.Authorization = `Bearer ${tok}`;
        }
        return adminApi(original);
      } catch {
        setAdminAccessToken(null);
        window.dispatchEvent(new Event('gcb_admin_auth_expired'));
      }
    }
    if (error.response?.status === 428) {
      window.dispatchEvent(new CustomEvent('gcb_admin_step_up_required'));
    }
    return Promise.reject(error);
  }
);

export const adminAuthApi = {
  bootstrapStatus: () => adminApi.get<{ needs_bootstrap: boolean; environment: string }>('/admin/auth/bootstrap-status'),
  bootstrapOwner: (payload: { email: string; name: string; password: string }) =>
    adminApi.post('/admin/auth/bootstrap', payload),
  login: (email: string, password: string) =>
    adminApi.post('/admin/auth/login', { email, password }),
  enrollMfa: (challenge_token: string, totp_code: string) =>
    adminApi.post('/admin/auth/mfa/enroll', { challenge_token, totp_code }),
  verifyMfa: (challenge_token: string, payload: { totp_code?: string; recovery_code?: string }) =>
    adminApi.post('/admin/auth/mfa/verify', { challenge_token, ...payload }),
  stepUp: (password: string, totp_code: string) =>
    adminApi.post<{ step_up_verified: boolean; valid_until: string }>('/admin/auth/step-up', {
      password,
      totp_code,
    }),
  logout: () => adminApi.post('/admin/auth/logout'),
  me: () => adminApi.get<StaffProfile>('/admin/auth/me'),
  previewInvite: (token: string) =>
    adminApi.get<{ email: string; name: string; role_id: string; mfa_enabled: boolean; expires_at: string }>(
      `/admin/auth/invite/${encodeURIComponent(token)}`
    ),
  acceptInvite: (token: string, password: string) =>
    adminApi.post('/admin/auth/accept-invite', { token, password }),
  forgotPassword: (email: string) =>
    adminApi.post<{ message: string }>('/admin/auth/forgot-password', { email }),
  previewResetToken: (token: string) =>
    adminApi.get<{ valid: boolean; email: string; mfa_enabled: boolean; expires_at: string }>(
      `/admin/auth/reset-password/${encodeURIComponent(token)}`
    ),
  resetPassword: (token: string, password: string) =>
    adminApi.post<{ message: string }>('/admin/auth/reset-password', { token, password }),
};
