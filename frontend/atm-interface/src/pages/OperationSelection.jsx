import { useAtmSession } from '../context/AtmSession.jsx';
import { maskIdentifier } from '../utils/identity.js';

// Seul le retrait est propose : aucune route DAB autorisee ne permet de consulter le solde.
export default function OperationSelection() {
  const { state, chooseOperation, gotoIdentify, cancel } = useAtmSession();
  return (
    <section className="page">
      <h1>Choisissez une opération</h1>
      <p className="hint">Identification : {maskIdentifier(state.identifier)}</p>
      <div className="actions">
        <button type="button" className="big" onClick={chooseOperation}>Retrait d'espèces</button>
      </div>
      <div className="actions">
        <button type="button" className="secondary" onClick={gotoIdentify}>Modifier l'identification</button>
        <button type="button" className="secondary" onClick={cancel}>Annuler</button>
      </div>
    </section>
  );
}
