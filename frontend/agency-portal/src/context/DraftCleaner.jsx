import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { useEnrollmentDraft } from './EnrollmentDraft.jsx';

// Le brouillon d'enrolement (identite saisie) ne survit pas a la sortie des
// ecrans d'enrolement : il est efface des qu'on navigue ailleurs.
export default function DraftCleaner() {
  const { pathname } = useLocation();
  const { clearDraft } = useEnrollmentDraft();
  useEffect(() => {
    if (!pathname.startsWith('/enrolement')) clearDraft();
  }, [pathname, clearDraft]);
  return null;
}
