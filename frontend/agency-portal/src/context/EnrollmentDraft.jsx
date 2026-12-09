import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { useSession } from './SessionContext.jsx';

const DraftContext = createContext(null);

// État intermédiaire entre les deux pages d'enrôlement : mémoire React seule,
// vidé à la déconnexion.
export function EnrollmentDraftProvider({ children }) {
  const { user } = useSession();
  const [draft, setDraft] = useState(null);
  const clearDraft = useCallback(() => setDraft(null), []);
  useEffect(() => {
    if (!user) setDraft(null);
  }, [user]);
  const value = useMemo(() => ({ draft, setDraft, clearDraft }), [draft, clearDraft]);
  return <DraftContext.Provider value={value}>{children}</DraftContext.Provider>;
}

export function useEnrollmentDraft() {
  const context = useContext(DraftContext);
  if (!context) throw new Error('useEnrollmentDraft hors EnrollmentDraftProvider');
  return context;
}
