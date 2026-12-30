import React from 'react';
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { AdminAuthProvider, useAdminAuth } from './context/AdminAuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { AdminShell } from './components/AdminShell';
import { LoadingSkeleton } from './components/Primitives';
import { LoginPage } from './pages/LoginPage';
import { AcceptInvitePage } from './pages/AcceptInvitePage';
import { ForgotPasswordPage } from './pages/ForgotPasswordPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { OverviewPage } from './pages/OverviewPage';
import { TenantsPage } from './pages/TenantsPage';
import { UsersStaffPage } from './pages/UsersStaffPage';
import { UsageCogsPage } from './pages/UsageCogsPage';
import { ConfigPage } from './pages/ConfigPage';
import { KbOpsPage } from './pages/KbOpsPage';
import { ObservabilityPage } from './pages/ObservabilityPage';
import { SecurityPage } from './pages/SecurityPage';
import { AuditGovernancePage } from './pages/AuditGovernancePage';
import { SupportPage } from './pages/SupportPage';
import { KeysWebhooksPage } from './pages/KeysWebhooksPage';
import { AbuseFraudPage } from './pages/AbuseFraudPage';
import { AnalyticsPage } from './pages/AnalyticsPage';

const RequireStaffAuth: React.FC = () => {
  const { staff, loading } = useAdminAuth();
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-white dark:bg-[#17171c] p-8">
        <div className="w-full max-w-md">
          <LoadingSkeleton rows={4} />
        </div>
      </div>
    );
  }
  if (!staff) {
    return <Navigate to="/login" replace />;
  }
  return <Outlet />;
};

const RequireModule: React.FC<{ module: string; altModule?: string; children: React.ReactNode }> = ({
  module,
  altModule,
  children,
}) => {
  const { canRead } = useAdminAuth();
  if (!canRead(module) && !(altModule && canRead(altModule))) {
    return (
      <div className="rounded-[8px] border border-[#b30000]/40 bg-[#fff5f5] dark:bg-[#b30000]/15 p-6 text-sm text-[#b30000] dark:text-[#ffad9b]">
        Access denied: your staff role does not grant permission to view the <code>{module}</code> module.
      </div>
    );
  }
  return <>{children}</>;
};

export const App: React.FC = () => (
  <ThemeProvider>
    <AdminAuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/accept-invite" element={<AcceptInvitePage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route element={<RequireStaffAuth />}>
            <Route element={<AdminShell />}>
              <Route path="/overview" element={<RequireModule module="overview"><OverviewPage /></RequireModule>} />
              <Route path="/tenants" element={<RequireModule module="tenants"><TenantsPage /></RequireModule>} />
              <Route path="/tenants/:tenantId" element={<RequireModule module="tenants"><TenantsPage /></RequireModule>} />
              <Route path="/tenants/:tenantId/:tab" element={<RequireModule module="tenants"><TenantsPage /></RequireModule>} />
              <Route path="/users-staff" element={<RequireModule module="users_staff"><UsersStaffPage /></RequireModule>} />
              <Route path="/usage-cogs" element={<RequireModule module="usage_cogs"><UsageCogsPage /></RequireModule>} />
              <Route path="/config" element={<RequireModule module="config"><ConfigPage /></RequireModule>} />
              <Route path="/kb-ops" element={<RequireModule module="kb_ops"><KbOpsPage /></RequireModule>} />
              <Route path="/observability" element={<RequireModule module="observability"><ObservabilityPage /></RequireModule>} />
              <Route path="/security" element={<RequireModule module="security_compliance"><SecurityPage /></RequireModule>} />
              <Route path="/audit" element={<RequireModule module="audit_log" altModule="security_compliance"><AuditGovernancePage /></RequireModule>} />
              <Route path="/support" element={<RequireModule module="support_tools"><SupportPage /></RequireModule>} />
              <Route path="/keys-webhooks" element={<RequireModule module="keys_webhooks"><KeysWebhooksPage /></RequireModule>} />
              <Route path="/abuse" element={<RequireModule module="abuse_fraud"><AbuseFraudPage /></RequireModule>} />
              <Route path="/analytics" element={<RequireModule module="analytics"><AnalyticsPage /></RequireModule>} />
              <Route path="/" element={<Navigate to="/overview" replace />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/overview" replace />} />
        </Routes>
      </BrowserRouter>
    </AdminAuthProvider>
  </ThemeProvider>
);
