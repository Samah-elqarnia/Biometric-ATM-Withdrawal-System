import { Navigate, Route, Routes } from 'react-router-dom';
import { EnrollmentDraftProvider } from './context/EnrollmentDraft.jsx';
import { SessionProvider, useSession } from './context/SessionContext.jsx';
import DraftCleaner from './context/DraftCleaner.jsx';
import Layout from './components/Layout.jsx';
import RequireRole from './components/RequireRole.jsx';
import AccessDenied from './pages/AccessDenied.jsx';
import Audit from './pages/Audit.jsx';
import BiometricEnrollment from './pages/BiometricEnrollment.jsx';
import ClientDetails from './pages/ClientDetails.jsx';
import ClientRegistration from './pages/ClientRegistration.jsx';
import Clients from './pages/Clients.jsx';
import Dashboard from './pages/Dashboard.jsx';
import FallbackWithdrawal from './pages/FallbackWithdrawal.jsx';
import Login from './pages/Login.jsx';
import Metrics from './pages/Metrics.jsx';
import { ROUTES, homePathFor } from './utils/rbac.js';

function Guarded({ routeKey, children }) {
  return <RequireRole routeKey={routeKey}>{children}</RequireRole>;
}

function Home() {
  const { user } = useSession();
  return <Navigate to={user ? homePathFor(user.role) : '/login'} replace />;
}

export function AppRoutes() {
  return (
    <>
    <DraftCleaner />
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/" element={<Home />} />
      <Route element={<AuthenticatedLayout />}>
        <Route path={ROUTES.dashboard.path} element={<Guarded routeKey="dashboard"><Dashboard /></Guarded>} />
        <Route path={ROUTES.clients.path} element={<Guarded routeKey="clients"><Clients /></Guarded>} />
        <Route path={ROUTES.clientDetails.path} element={<Guarded routeKey="clientDetails"><ClientDetails /></Guarded>} />
        <Route path={ROUTES.registration.path} element={<Guarded routeKey="registration"><ClientRegistration /></Guarded>} />
        <Route path={ROUTES.biometric.path} element={<Guarded routeKey="biometric"><BiometricEnrollment /></Guarded>} />
        <Route path={ROUTES.fallback.path} element={<Guarded routeKey="fallback"><FallbackWithdrawal /></Guarded>} />
        <Route path={ROUTES.audit.path} element={<Guarded routeKey="audit"><Audit /></Guarded>} />
        <Route path={ROUTES.metrics.path} element={<Guarded routeKey="metrics"><Metrics /></Guarded>} />
        <Route path="/acces-refuse" element={<AccessDenied />} />
      </Route>
      <Route path="*" element={<Home />} />
    </Routes>
    </>
  );
}

function AuthenticatedLayout() {
  const { user } = useSession();
  if (!user) return <Navigate to="/login" replace />;
  return <Layout />;
}

export default function App() {
  return (
    <SessionProvider>
      <EnrollmentDraftProvider>
        <AppRoutes />
      </EnrollmentDraftProvider>
    </SessionProvider>
  );
}
