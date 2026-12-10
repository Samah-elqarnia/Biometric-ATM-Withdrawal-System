import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ClientForm from '../components/ClientForm.jsx';
import { useEnrollmentDraft } from '../context/EnrollmentDraft.jsx';
import { EMPTY_IDENTITY, validateIdentity } from '../utils/identity.js';

// Etape 1/2 : identite, consentement, CNIE verifiee. Rien n'est envoye au serveur ici.
export default function ClientRegistration() {
  const { draft, setDraft } = useEnrollmentDraft();
  const [value, setValue] = useState(draft || EMPTY_IDENTITY);
  const [errors, setErrors] = useState({});
  const navigate = useNavigate();

  function submit(event) {
    event.preventDefault();
    const found = validateIdentity(value);
    setErrors(found);
    if (Object.keys(found).length === 0) {
      setDraft(value);
      navigate('/enrolement/biometrie');
    }
  }

  return (
    <section className="page">
      <h1>Enrôlement : identité du client (étape 1 sur 2)</h1>
      <form onSubmit={submit} noValidate>
        <ClientForm value={value} onChange={setValue} errors={errors} />
        <button type="submit">Continuer vers la capture biométrique</button>
      </form>
    </section>
  );
}
