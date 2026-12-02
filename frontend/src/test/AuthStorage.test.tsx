import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import axios, { AxiosHeaders, InternalAxiosRequestConfig } from 'axios';
import {
  api,
  getAccessToken,
  refreshAccessToken,
  setAccessToken,
} from '../api/client';
import { AuthProvider, useAuth } from '../context/AuthContext';

const TestAuthConsumer: React.FC = () => {
  const { user, loading, logout } = useAuth();
  if (loading) return <div>loading</div>;
  if (!user) return <div>unauthenticated</div>;
  return (
    <div>
      <span>{user.email}</span>
      <button onClick={() => void logout()}>logout</button>
    </div>
  );
};

describe('Memory-only access token & HttpOnly refresh cookie flow', () => {
  const originalAdapter = api.defaults.adapter;

  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    setAccessToken(null, { broadcast: false });
  });

  afterEach(() => {
    api.defaults.adapter = originalAdapter;
    setAccessToken(null, { broadcast: false });
    vi.restoreAllMocks();
  });

  it('stores access token only in memory and never in localStorage or sessionStorage', () => {
    setAccessToken('in-memory-jwt', { broadcast: false });

    expect(getAccessToken()).toBe('in-memory-jwt');
    expect(localStorage.getItem('gcb_access_token')).toBeNull();
    expect(sessionStorage.getItem('gcb_access_token')).toBeNull();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('scrubs legacy gcb_access_token from localStorage on module initialization', async () => {
    vi.resetModules();
    localStorage.setItem('gcb_access_token', 'stale-legacy-token');
    const originalBC = globalThis.BroadcastChannel;
    // Prevent leaked BroadcastChannel listener across resetModules in jsdom
    (globalThis as unknown as { BroadcastChannel?: typeof BroadcastChannel }).BroadcastChannel = undefined;

    try {
      const freshClient = await import('../api/client');
      expect(freshClient.getAccessToken()).toBeNull();
      expect(localStorage.getItem('gcb_access_token')).toBeNull();
    } finally {
      (globalThis as unknown as { BroadcastChannel?: typeof BroadcastChannel }).BroadcastChannel = originalBC;
    }
  });

  it('deduplicates concurrent refreshAccessToken calls into a single /auth/refresh request', async () => {
    let resolveRefresh!: (val: { data: { access_token: string } }) => void;
    const postSpy = vi.spyOn(axios, 'post').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRefresh = resolve;
        })
    );

    const p1 = refreshAccessToken();
    const p2 = refreshAccessToken();

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(postSpy).toHaveBeenCalledWith(
      '/auth/refresh',
      {},
      { withCredentials: true }
    );

    resolveRefresh({ data: { access_token: 'rotated-jwt' } });
    const [t1, t2] = await Promise.all([p1, p2]);

    expect(t1).toBe('rotated-jwt');
    expect(t2).toBe('rotated-jwt');
    expect(getAccessToken()).toBe('rotated-jwt');
    expect(localStorage.getItem('gcb_access_token')).toBeNull();
  });

  it('rehydrates AuthProvider session on reload via /auth/refresh cookie without localStorage', async () => {
    const postSpy = vi.spyOn(axios, 'post').mockResolvedValue({
      data: { access_token: 'refreshed-jwt' },
    });

    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      if (config.url === '/auth/me') {
        expect(config.headers?.Authorization).toBe('Bearer refreshed-jwt');
        return {
          data: { id: 'u-1', email: 'user@example.com', created_at: '2026-01-01T00:00:00Z' },
          status: 200,
          statusText: 'OK',
          headers: {},
          config,
        };
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    render(
      <AuthProvider>
        <TestAuthConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('user@example.com')).toBeTruthy();
    });

    expect(postSpy).toHaveBeenCalledWith('/auth/refresh', {}, { withCredentials: true });
    expect(getAccessToken()).toBe('refreshed-jwt');
    expect(localStorage.getItem('gcb_access_token')).toBeNull();
  });

  it('leaves user unauthenticated when /auth/refresh fails and clears in-memory token on logout', async () => {
    vi.spyOn(axios, 'post').mockRejectedValueOnce(new Error('401 No refresh cookie'));

    render(
      <AuthProvider>
        <TestAuthConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('unauthenticated')).toBeTruthy();
    });
    expect(getAccessToken()).toBeNull();
  });

  it('refreshes expired token via 401 interceptor and retries the original request', async () => {
    setAccessToken('expired-jwt', { broadcast: false });

    vi.spyOn(axios, 'post').mockResolvedValueOnce({
      data: { access_token: 'fresh-jwt' },
    });

    let attempts = 0;
    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      attempts += 1;
      if (attempts === 1) {
        const err = new axios.AxiosError(
          'Unauthorized',
          'ERR_BAD_REQUEST',
          config,
          null,
          {
            status: 401,
            statusText: 'Unauthorized',
            headers: {},
            config,
            data: { detail: 'Token has expired.' },
          }
        );
        throw err;
      }

      return {
        data: [{ id: 'kb-1' }],
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
      };
    };

    const res = await api.get('/knowledge-bases');

    expect(res.status).toBe(200);
    expect(attempts).toBe(2);
    expect(getAccessToken()).toBe('fresh-jwt');
  });

  it('clears memory token and dispatches gcb_auth_expired when 401 refresh fails', async () => {
    setAccessToken('expired-jwt', { broadcast: false });
    vi.spyOn(axios, 'post').mockRejectedValueOnce(new Error('Refresh expired'));

    const expiredListener = vi.fn();
    window.addEventListener('gcb_auth_expired', expiredListener);

    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      throw new axios.AxiosError(
        'Unauthorized',
        'ERR_BAD_REQUEST',
        config,
        null,
        {
          status: 401,
          statusText: 'Unauthorized',
          headers: {},
          config,
          data: { detail: 'Token has expired.' },
        }
      );
    };

    await expect(api.get('/knowledge-bases')).rejects.toThrow();
    expect(getAccessToken()).toBeNull();
    expect(expiredListener).toHaveBeenCalledTimes(1);

    window.removeEventListener('gcb_auth_expired', expiredListener);
  });

  it('clears in-memory token and user state on logout', async () => {
    setAccessToken('active-jwt', { broadcast: false });

    api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      if (config.url === '/auth/me') {
        return {
          data: { id: 'u-1', email: 'admin@example.com', created_at: '2026-01-01T00:00:00Z' },
          status: 200,
          statusText: 'OK',
          headers: {},
          config,
        };
      }
      if (config.url === '/auth/logout') {
        return {
          data: null,
          status: 204,
          statusText: 'No Content',
          headers: {},
          config,
        };
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    render(
      <AuthProvider>
        <TestAuthConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('admin@example.com')).toBeTruthy();
    });

    await act(async () => {
      screen.getByText('logout').click();
    });

    await waitFor(() => {
      expect(screen.getByText('unauthenticated')).toBeTruthy();
    });
    expect(getAccessToken()).toBeNull();
  });
});
