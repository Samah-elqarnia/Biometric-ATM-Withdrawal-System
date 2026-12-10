import { useRef, useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import FaceImageUpload from '../components/FaceImageUpload.jsx';
import FingerprintImageUpload from '../components/FingerprintImageUpload.jsx';
import EnrollmentStatus from '../components/EnrollmentStatus.jsx';
import TotpQr from '../components/TotpQr.jsx';
import { useEnrollmentDraft } from '../context/EnrollmentDraft.jsx';
import { enroll } from '../services/enrollmentService.js';
import { createSingleFlight } from '../utils/singleFlight.js';

// Etape 2/2 : images + envoi reel a POST /enroll.
export default function BiometricEnrollment() {
  const { draft, clearDraft } = useEnrollmentDraft();
  const navigate = useNavigate();
  const [face, setFace] = useState(null);
  const [fingerprint, setFingerprint] = useState(null);
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState(null);
  const [clientId, setClientId] = useState(null);
  const [totpUri, setTotpUri] = useState(null);
  const [missingUri, setMissingUri] = useState(false);
  const flight = useRef(createSingleFlight());

  // Apres un succes le brouillon est vide : on reste sur l'ecran de resultat.
  if (!draft && status !== 'success') return <Navigate to="/enrolement" replace />;

  async function submit(event) {
    event.preventDefault();
    if (!face || !fingerprint) {
      setStatus('error');
      setError({ code: 'validation_error', status: 422, errors: [
        ...(face ? [] : [{ loc: ['body', 'face_image'] }]),
        ...(fingerprint ? [] : [{ loc: ['body', 'fingerprint_image'] }]),
      ] });
      return;
    }
    await flight.current.run(async () => {
      setStatus('loading');
      setError(null);
      try {
        const result = await enroll(draft, face, fingerprint);
        setClientId(result.client_id);
        if (typeof result.totp_uri === 'string' && result.totp_uri) setTotpUri(result.totp_uri);
        else setMissingUri(true);
        // Identite et images ne sont plus necessaires : on les oublie.
        clearDraft();
        setFace(null);
        setFingerprint(null);
        setStatus('success');
      } catch (err) {
        setError(err);
        setStatus('error');
      }
    });
  }

  const loading = status === 'loading';
  return (
    <section className="page">
      <h1>Enrôlement : captures biométriques (étape 2 sur 2)</h1>
      {status !== 'success' ? (
        <form onSubmit={submit} noValidate>
          <FaceImageUpload file={face} onChange={setFace} disabled={loading} />
          <FingerprintImageUpload file={fingerprint} onChange={setFingerprint} disabled={loading} />
          <div className="actions">
            <button type="button" className="secondary" onClick={() => navigate('/enrolement')} disabled={loading}>Retour</button>
            <button type="submit" disabled={loading}>{loading ? 'Envoi en cours…' : 'Enrôler le client'}</button>
          </div>
        </form>
      ) : null}
      <EnrollmentStatus status={status} error={error} clientId={clientId} />
      {status === 'success' && missingUri ? (
        <div className="notice notice-warn" role="status">Le serveur n'a renvoyé aucun code TOTP pour ce client.</div>
      ) : null}
      {status === 'success' ? (
        <p>
          <Link to={`/clients/${encodeURIComponent(clientId)}`}>Ouvrir la fiche client</Link>
          {' - '}
          <Link to="/enrolement">Enrôler un autre client</Link>
        </p>
      ) : null}
      {totpUri ? <TotpQr uri={totpUri} onClose={() => setTotpUri(null)} /> : null}
    </section>
  );
}
