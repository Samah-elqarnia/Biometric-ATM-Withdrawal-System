import { useAtmSession } from '../context/AtmSession.jsx';
import StatusMessage from '../components/StatusMessage.jsx';

const NOTICES = {
  inactivity: "Session fermée pour inactivité. Toutes les données ont été effacées.",
  challenge_expired: 'Le délai de la demande est dépassé. Toutes les données ont été effacées : recommencez.',
};

export default function Welcome() {
  const { state, start } = useAtmSession();
  return (
    <section className="page">
      <h1>Bienvenue</h1>
      <p>Retrait d'espèces sans carte, par vérification biométrique (visage et empreinte).</p>
      <StatusMessage kind="warn">{NOTICES[state.notice]}</StatusMessage>
      <div className="actions">
        <button type="button" className="big" onClick={start}>Commencer</button>
      </div>
      <p className="hint">Prototype académique : banque, clients, soldes et biométrie sont fictifs ou synthétiques.</p>
    </section>
  );
}
