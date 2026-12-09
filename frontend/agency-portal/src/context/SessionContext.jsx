import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import * as authService from '../services/authService.js';
import { clearToken, setUnauthorizedHandler } from '../services/api.js';

export const SessionContext = createContext(null);

const MAX_TIMER_MS = 2 ** 31 - 1;

export function SessionProvider({ children }) {
  // {user: {id, username, role}, expiresAt} : memoire React uniquement.
  const [session, setSession] = useState(null);
  const [notice, setNotice] = useState(null);

  const endLocally = useCallback((message) => {
    clearToken();
    setSession(null);
    setNotice(message || null);
  }, []);

  // 401 sur une requete authentifiee : nettoyage et retour à la connexion.
  useEffect(() => {
    setUnauthorizedHandler(() => endLocally('Session expirée ou invalide. Reconnectez-vous.'));
    return () => setUnauthorizedHandler(null);
  }, [endLocally]);

  // Minuteur sur expires_at (/auth/me) : déconnexion locale à l'échéance.
  const expiresAt = session?.expiresAt;
  useEffect(() => {
    if (!expiresAt) return undefined;
    const delay = Math.min(Math.max(Date.parse(expiresAt) - Date.now(), 0), MAX_TIMER_MS);
    const timer = setTimeout(() => endLocally('Session expirée. Reconnectez-vous.'), delay);
    return () => clearTimeout(timer);
  }, [expiresAt, endLocally]);

  const login = useCallback(async (username, password) => {
    setNotice(null);
    const result = await authService.login(username, password);
    setSession(result);
    return result;
  }, []);

  const logout = useCallback(async () => {
    let message = null;
    try {
      await authService.logout();
    } catch (error) {
      // 401 : le jeton était déjà invalide ; autre échec : révocation non confirmée.
      if (!error || error.status !== 401) {
        message = 'Déconnexion locale effectuée, mais la révocation distante du jeton n\'est pas confirmée.';
      }
    }
    endLocally(message);
  }, [endLocally]);

  const value = useMemo(
    () => ({
      user: session ? session.user : null,
      expiresAt: session ? session.expiresAt : null,
      notice,
      dismissNotice: () => setNotice(null),
      login,
      logout,
    }),
    [session, notice, login, logout],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const context = useContext(SessionContext);
  if (!context) throw new Error('useSession doit être utilisé dans SessionProvider');
  return context;
}
