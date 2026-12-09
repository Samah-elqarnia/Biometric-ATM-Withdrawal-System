import ErrorNotice from './ErrorNotice.jsx';
import { validationFields } from '../utils/errors.js';

const FIELD_LABELS = {
  first_name: 'prénom',
  last_name: 'nom',
  cnie: 'CNIE',
  phone: 'téléphone',
  email: 'e-mail',
  consent: 'consentement',
  face_image: 'image du visage',
  fingerprint_image: "image de l'empreinte",
};

// status : 'idle' | 'loading' | 'success' | 'error'
export default function EnrollmentStatus({ status, error, clientId }) {
  if (status === 'loading') {
    return <div className="notice" role="status">Enrôlement en cours : extraction et chiffrement des gabarits…</div>;
  }
  if (status === 'success') {
    return (
      <div className="notice notice-ok" role="status">
        Client enrôlé avec succès (identifiant : {clientId}).
      </div>
    );
  }
  if (status === 'error' && error) {
    const fields = validationFields(error).map((name) => FIELD_LABELS[name] || name);
    return (
      <>
        <ErrorNotice error={error} />
        {fields.length ? <div className="notice notice-error">Champs concernés : {fields.join(', ')}.</div> : null}
      </>
    );
  }
  return null;
}
