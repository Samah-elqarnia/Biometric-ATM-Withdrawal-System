import { useEffect, useState } from 'react';
import { getMetrics, getRealMetrics } from '../services/metricsService.js';
import ErrorNotice from '../components/ErrorNotice.jsx';
import { isAccessDenied } from '../utils/errors.js';
import AccessDenied from './AccessDenied.jsx';

const MODALITIES = [
  ['face', 'Visage'],
  ['fingerprint', 'Empreinte'],
  ['fusion', 'Fusion (visage + empreinte)'],
];
// The real protocol has no paired face/fingerprint, so there is no fusion row.
const REAL_MODALITIES = [
  ['face', 'Visage'],
  ['fingerprint', 'Empreinte'],
];
const show = (value) => (value === undefined || value === null ? '-' : String(value));
const percent = (value) =>
  typeof value === 'number' ? `${(value * 100).toFixed(2)} %` : '-';

// Affiche ce que renvoient GET /metrics (synthétique) et GET /metrics/real, sans rien calculer.
export default function Metrics() {
  const [data, setData] = useState(null);
  const [real, setReal] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    getMetrics()
      .then((r) => !cancelled && setData(r))
      .catch((e) => !cancelled && setError(e));
    // Bloc facultatif : un 404 (désactivé ou non publié) le masque, sans bloquer la page.
    getRealMetrics()
      .then((r) => !cancelled && setReal(r))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  if (isAccessDenied(error)) return <AccessDenied />;
  const results = data && data.test_results && typeof data.test_results === 'object' ? data.test_results : null;
  const limitations = data && Array.isArray(data.limitations) ? data.limitations : [];
  const realRows = real
    ? REAL_MODALITIES.filter(([key]) => real[key] && real[key].test)
    : [];
  const realBound = real && real.fusion && typeof real.fusion.far_upper_bound === 'number'
    && typeof real.fusion.frr_lower_bound === 'number' ? real.fusion : null;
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
      {realRows.length ? (
        <section aria-labelledby="real-metrics">
          <h2 id="real-metrics">Résultats réels (données publiques)</h2>
          <div className="notice notice-warn">
            Visage : Olivetti Faces (64 × 64). Empreinte : SOCOFing (capture réelle contre variante
            Altered-Easy du même doigt). Seuils choisis sur les identités de validation, puis mesurés
            sur un test disjoint. Aucune fusion n'est affichée : aucune base publique ne donne visage
            et empreinte de la même personne.
          </div>
          <p>
            Statut : {show(real.status)} - modèle : {show(real.model_version)} - exécuté le : {show(real.executed_at)}
          </p>
          <table>
            <thead><tr><th>Modalité</th><th>FAR</th><th>FRR</th><th>EER</th></tr></thead>
            <tbody>
              {realRows.map(([key, label]) => (
                <tr key={key}>
                  <td>{label}</td>
                  <td>{percent(real[key].test.far)}</td>
                  <td>{percent(real[key].test.frr)}</td>
                  <td>{percent(real[key].test.eer)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {realBound ? (
            <p>
              Décision en ET, non mesurée : FAR fusion ≤ {percent(realBound.far_upper_bound)} et
              FRR fusion ≥ {percent(realBound.frr_lower_bound)}.
            </p>
          ) : null}
        </section>
      ) : null}
    </section>
  );
}
