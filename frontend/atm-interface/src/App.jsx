import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useAtmSession } from './context/AtmSession.jsx';
import { PATHS } from './context/sessionMachine.js';
import StatusMessage from './components/StatusMessage.jsx';
import BiometricVerification from './pages/BiometricVerification.jsx';
import ClientIdentification from './pages/ClientIdentification.jsx';
import OperationSelection from './pages/OperationSelection.jsx';
import TotpVerification from './pages/TotpVerification.jsx';
import TransactionResult from './pages/TransactionResult.jsx';
import Welcome from './pages/Welcome.jsx';
import Withdrawal from './pages/Withdrawal.jsx';

// Garde de navigation unique : l'URL ne decide jamais de l'etape, c'est l'etat
// en memoire. Toute URL qui ne correspond pas a l'etape courante (saisie
// directe, bouton retour apres une session terminee, chemin inconnu) est
// redirigee, sans historique, vers la page de l'etat courant (l'accueil quand
// aucune session n'est ouverte).
function Gate({ children }) {
  const { state } = useAtmSession();
  const { pathname } = useLocation();
  const target = PATHS[state.step];
  if (pathname !== target) return <Navigate to={target} replace />;
  return children;
}

export function AppRoutes() {
  const { warning } = useAtmSession();
  return (
    <div className="atm">
      <header className="topbar">
        <strong>Banque Démo (fictive)</strong>
        <span className="banner">Prototype académique : données fictives</span>
      </header>
      <main className="content">
        {warning !== null && (
          <StatusMessage kind="warn">{`Inactivité : retour à l'accueil et effacement des données dans ${warning} s. Touchez l'écran pour continuer.`}</StatusMessage>
        )}
        <Gate>
          <Routes>
            <Route path={PATHS.home} element={<Welcome />} />
            <Route path={PATHS.identify} element={<ClientIdentification />} />
            <Route path={PATHS.operation} element={<OperationSelection />} />
            <Route path={PATHS.amount} element={<Withdrawal />} />
            <Route path={PATHS.biometric} element={<BiometricVerification />} />
            <Route path={PATHS.totp} element={<TotpVerification />} />
            <Route path={PATHS.result} element={<TransactionResult />} />
            <Route path="*" element={<Navigate to={PATHS.home} replace />} />
          </Routes>
        </Gate>
      </main>
    </div>
  );
}

export default AppRoutes;
