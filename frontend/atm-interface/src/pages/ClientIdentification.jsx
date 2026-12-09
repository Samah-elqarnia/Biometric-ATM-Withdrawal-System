import { useState } from 'react';
import { useAtmSession } from '../context/AtmSession.jsx';
import StatusMessage from '../components/StatusMessage.jsx';

export default function ClientIdentification() {
  const { submitIdentifier, cancel } = useAtmSession();
  const [value, setValue] = useState('');
  const [error, setError] = useState('');

  function onSubmit(event) {
    event.preventDefault();
    if (!submitIdentifier(value)) {
      setError("Saisissez votre CNIE ou votre identifiant : lettres, chiffres et tirets, 36 caractères au plus.");
    }
  }

  return (
    <section className="page">
      <h1>Identification</h1>
      <form onSubmit={onSubmit} noValidate>
        <div className="field">
          <label htmlFor="identifier">CNIE ou identifiant client</label>
          <input
            id="identifier"
            type="password"
            autoComplete="off"
            autoCapitalize="characters"
            maxLength={36}
            value={value}
            onChange={(event) => { setValue(event.target.value); setError(''); }}
          />
          <span className="hint">La saisie est masquée.</span>
        </div>
        <StatusMessage kind="error">{error}</StatusMessage>
        <div className="actions">
          <button type="submit" className="big">Continuer</button>
          <button type="button" className="secondary" onClick={cancel}>Annuler</button>
        </div>
      </form>
    </section>
  );
}
