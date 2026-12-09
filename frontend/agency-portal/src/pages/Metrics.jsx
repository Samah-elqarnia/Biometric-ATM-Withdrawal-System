import { useEffect, useState } from 'react';
import { getMetrics } from '../services/metricsService.js';
import ErrorNotice from '../components/ErrorNotice.jsx';
import { isAccessDenied } from '../utils/errors.js';
import AccessDenied from './AccessDenied.jsx';

const MODALITIES = [
  ['face', 'Visage'],
  ['fingerprint', 'Empreinte'],
  ['fusion', 'Fusion (visage + empreinte)'],
];
const show = (value) => (value === undefined || value === null ? '-' : String(value));

// Affiche uniquement ce que renvoie GET /metrics (test_results), sans rien calculer.
export default function Metrics() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    getMetrics()
      .then((r) => !cancelled && setData(r))
      .catch((e) => !cancelled && setError(e));
    return () => {
      cancelled = true;
    };
  }, []);

  if (isAccessDenied(error)) return <AccessDenied />;
  const results = data && data.test_results && typeof data.test_results === 'object' ? data.test_results : null;
  const limitations = data && Array.isArray(data.limitations) ? data.limitations : [];
  return (
    <section className="page">
      <h1>Métriques d'évaluation</h1>
      <div className="notice notice-warn" role="note">
        Évaluation synthétique ; démonstrateur. Ces valeurs viennent de textures générées, pas de
        personnes réelles : elles ne démontrent aucune performance sur des visages ou des empreintes réels.
      </div>
      <ErrorNotice error={error} />
      {!data && !error ? <p role="status">Chargement…</p> : null}
      {data ? (
        <>
          <p>
            Statut : {show(data.status)} - modèle : {show(data.model_version)} - exécuté le : {show(data.executed_at)}
          </p>
          {data.dataset ? (
            <p>Jeu de données : {show(data.dataset.type)} ({show(data.dataset.origin)}).</p>
          ) : null}
          {data.dataset && data.dataset.test_trials ? (
            <p>
              Essais de test : {show(data.dataset.test_trials.genuine)} authentiques et{' '}
              {show(data.dataset.test_trials.impostor)} imposteurs. Un taux de 0 sur un si petit
              échantillon synthétique n'est pas une preuve de performance.
            </p>
          ) : null}
          {results ? (
            <table>
              <thead><tr><th>Modalité</th><th>FAR</th><th>FRR</th><th>EER</th></tr></thead>
              <tbody>
                {MODALITIES.filter(([key]) => results[key]).map(([key, label]) => (
                  <tr key={key}>
                    <td>{label}</td><td>{show(results[key].far)}</td><td>{show(results[key].frr)}</td><td>{show(results[key].eer)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>Aucun résultat de test disponible dans la réponse.</p>}
          {limitations.length ? (
            <>
              <h2>Limites annoncées</h2>
              <ul>{limitations.map((text, index) => <li key={index}>{String(text)}</li>)}</ul>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
