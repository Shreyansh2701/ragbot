import React from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export const ProtectedRoute: React.FC = () => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-white dark:bg-[#17171c] text-[#17171c] dark:text-white">
        <div className="flex items-center gap-3 rounded-[32px] border border-[#d9d9dd] dark:border-[#2c2c35] bg-[#eeece7] dark:bg-[#111115] px-5 py-2.5 text-sm font-medium text-[#17171c] dark:text-white">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-[#003c33] dark:border-[#edfce9] border-t-transparent" />
          <span>Authenticating session...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Outlet />;
};
