import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { adminAuthApi, refreshAdminToken, setAdminAccessToken } from '../api/client';
import { StaffProfile } from '../types';

interface AdminAuthContextValue {
  staff: StaffProfile | null;
  loading: boolean;
  stepUpOpen: boolean;
  setStepUpOpen: (v: boolean) => void;
  completeAuthSession: (accessToken: string) => Promise<void>;
  refreshProfile: () => Promise<void>;
  logout: () => Promise<void>;
  canRead: (module: string) => boolean;
  canWrite: (module: string) => boolean;
  canApprove: (module: string) => boolean;
}

const AdminAuthContext = createContext<AdminAuthContextValue | null>(null);

export const AdminAuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [staff, setStaff] = useState<StaffProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [stepUpOpen, setStepUpOpen] = useState(false);

  const refreshProfile = useCallback(async () => {
    const res = await adminAuthApi.me();
    setStaff(res.data);
  }, []);

  const completeAuthSession = useCallback(
    async (accessToken: string) => {
      setAdminAccessToken(accessToken);
      await refreshProfile();
    },
    [refreshProfile]
  );

  const logout = useCallback(async () => {
    try {
      await adminAuthApi.logout();
    } catch {
      // ignore
    } finally {
      setAdminAccessToken(null);
      setStaff(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await refreshAdminToken();
        const me = await adminAuthApi.me();
        if (active) setStaff(me.data);
      } catch {
        if (active) setStaff(null);
      } finally {
        if (active) setLoading(false);
      }
    })();

    const onExpired = () => {
      setStaff(null);
    };
    const onStepUp = () => setStepUpOpen(true);
    window.addEventListener('gcb_admin_auth_expired', onExpired);
    window.addEventListener('gcb_admin_step_up_required', onStepUp);
    return () => {
      active = false;
      window.removeEventListener('gcb_admin_auth_expired', onExpired);
      window.removeEventListener('gcb_admin_step_up_required', onStepUp);
    };
  }, []);

  const canRead = useCallback(
    (mod: string) => {
      if (!staff) return false;
      const perms = staff.permissions[mod] || [];
      return perms.some((p) => p === 'R' || p.startsWith('R_') || p === 'B');
    },
    [staff]
  );

  const canWrite = useCallback(
    (mod: string) => {
      if (!staff) return false;
      const perms = staff.permissions[mod] || [];
      return perms.some((p) => p === 'W' || p.startsWith('W_'));
    },
    [staff]
  );

  const canApprove = useCallback(
    (mod: string) => {
      if (!staff) return false;
      const perms = staff.permissions[mod] || [];
      return perms.includes('A');
    },
    [staff]
  );

  return (
    <AdminAuthContext.Provider
      value={{
        staff,
        loading,
        stepUpOpen,
        setStepUpOpen,
        completeAuthSession,
        refreshProfile,
        logout,
        canRead,
        canWrite,
        canApprove,
      }}
    >
      {children}
    </AdminAuthContext.Provider>
  );
};

export const useAdminAuth = () => {
  const ctx = useContext(AdminAuthContext);
  if (!ctx) throw new Error('useAdminAuth must be used inside AdminAuthProvider');
  return ctx;
};
