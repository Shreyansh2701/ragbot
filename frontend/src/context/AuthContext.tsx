import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { User } from '../types';
import { authApi, setAccessToken, getAccessToken, refreshAccessToken } from '../api/client';

interface AuthContextType {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (
    email: string,
    password: string,
    workspaceName?: string,
    inviteToken?: string
  ) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const userRef = useRef<User | null>(null);
  userRef.current = user;

  useEffect(() => {
    let cancelled = false;

    const fetchCurrentUser = async () => {
      try {
        if (!getAccessToken()) {
          await refreshAccessToken();
        }
        if (cancelled) return;
        const res = await authApi.me();
        if (!cancelled) {
          setUser(res.data);
        }
      } catch {
        if (!cancelled) {
          setUser(null);
          setAccessToken(null, { broadcast: false });
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    fetchCurrentUser();

    const handleAuthExpired = () => {
      setUser(null);
      setAccessToken(null, { broadcast: false });
    };

    const handleAuthSynced = async () => {
      if (userRef.current) return;
      try {
        const res = await authApi.me();
        if (!cancelled) {
          setUser(res.data);
        }
      } catch {
        // Ignore if synced token is no longer valid
      }
    };

    window.addEventListener('gcb_auth_expired', handleAuthExpired);
    window.addEventListener('gcb_auth_synced', handleAuthSynced);
    return () => {
      cancelled = true;
      window.removeEventListener('gcb_auth_expired', handleAuthExpired);
      window.removeEventListener('gcb_auth_synced', handleAuthSynced);
    };
  }, []);

  const login = async (email: string, password: string) => {
    const res = await authApi.login(email, password);
    setAccessToken(res.data.access_token);
    const userRes = await authApi.me();
    setUser(userRes.data);
  };

  const register = async (
    email: string,
    password: string,
    workspaceName?: string,
    inviteToken?: string
  ) => {
    const res = await authApi.register(email, password, workspaceName, inviteToken);
    setAccessToken(res.data.access_token);
    const userRes = await authApi.me();
    setUser(userRes.data);
  };

  const logout = async () => {
    try {
      await authApi.logout();
    } catch {
      // ignore logout errors
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

