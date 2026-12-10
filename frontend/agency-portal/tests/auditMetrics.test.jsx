import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Audit from '../src/pages/Audit.jsx';
import Metrics from '../src/pages/Metrics.jsx';
import { calls, denied, jsonResponse, mockFetch, renderAs } from './helpers.jsx';

afterEach(() => vi.unstubAllGlobals());
const event = (i) => ({ id: `e${i}`, sequence: i, event_type: i % 2 ? 'staff_login' : 'enrollment_created', actor_id: 'a', subject_id: null, detail: 'd', created_at: '2026-12-09T02:00:00', hmac: 'h' });

function auditBackend({ integrity = { valid: true, checked: 12, broken_event_id: null, reason: '' }, events = [event(1), event(2)] } = {}) {
  return mockFetch((path) => (path.startsWith('/audit/integrity') ? jsonResponse(integrity) : jsonResponse(events)));
}

describe('Audit', () => {
  it('chemins reels, lecture seule, indicateur valide, pagination 50', async () => {
    const user = userEvent.setup();
    const fetchMock = auditBackend({ events: Array.from({ length: 50 }, (_, i) => event(i + 1)) });
    renderAs('auditor', <Audit />);
    expect(await screen.findByText(/chaîne valide \(12 événements vérifiés\)/)).toBeInTheDocument();
    const urls = calls(fetchMock).map((c) => c.url).sort();
    expect(urls).toEqual(['/api/audit/events?limit=50&offset=0', '/api/audit/integrity']);
    expect(calls(fetchMock).every((c) => c.method === 'GET')).toBe(true);
    expect(screen.queryByRole('button', { name: /supprimer|modifier|purger/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Suivant' }));
    await screen.findByText(/chaîne valide/);
    expect(calls(fetchMock).map((c) => c.url)).toContain('/api/audit/events?limit=50&offset=50');
  });

  it('chaine non valide : alerte visible avec evenement et raison', async () => {
    auditBackend({ integrity: { valid: false, checked: 5, broken_event_id: 'evt-cassé', reason: 'hmac_mismatch' } });
    renderAs('auditor', <Audit />);
    const alert = await screen.findByText(/CHAÎNE NON VALIDE/);
    expect(alert).toHaveTextContent('evt-cassé');
    expect(alert).toHaveTextContent('hmac_mismatch');
    expect(alert.closest('[role="alert"]')).not.toBeNull();
    expect(screen.queryByText(/chaîne valide/)).not.toBeInTheDocument();
  });

  it('403 : ecran Acces refuse (evenements)', async () => {
    mockFetch((path) => (path.startsWith('/audit/integrity') ? jsonResponse({ valid: true, checked: 0 }) : denied()));
    renderAs('auditor', <Audit />);
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });

  it('403 : ecran Acces refuse (integrite)', async () => {
    mockFetch((path) => (path.startsWith('/audit/integrity') ? denied() : jsonResponse([])));
    renderAs('auditor', <Audit />);
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });

  it('filtre local par type', async () => {
    const user = userEvent.setup();
    auditBackend();
    renderAs('auditor', <Audit />);
    await screen.findByText('staff_login');
    await user.type(screen.getByLabelText(/Filtrer par type/), 'enrollment');
    expect(screen.queryByText('staff_login')).not.toBeInTheDocument();
    expect(screen.getByText('enrollment_created')).toBeInTheDocument();
  });
});

const METRICS = {
  status: 'synthetic_demonstration', model_version: 'demo-v1', executed_at: '2026-12-07T15:19:00+00:00',
  dataset: { type: 'synthetic-demo', origin: 'generated textures', test_trials: { genuine: 40, impostor: 300 } },
  test_results: {
    face: { far: 0.0, frr: 0.0, eer: 0.0, threshold: 0.9781 },
    fingerprint: { far: 0.0133, frr: 0.0, eer: 0.0067, threshold: 0.9072 },
    fusion: { far: 0.0, frr: 0.0, eer: 0.0, threshold: 0.9378 },
  },
  limitations: ['Synthetic textures cannot establish accuracy on real people'],
  face: { far: 0.36 },
};

const REAL_METRICS = {
  status: 'real_datasets_single_modality', model_version: 'demo-v1',
  executed_at: '2026-12-10T21:56:17+00:00',
  face: { test: { far: 0.04, frr: 0.15, eer: 0.13666666666666666 } },
  fingerprint: { test: { far: 0.014035087719298246, frr: 0.0625, eer: 0.04166666666666661 } },
  fusion: { measured: false, far_upper_bound: 0.014035087719298246, frr_lower_bound: 0.15 },
};

const metricsBackend = (real = REAL_METRICS) =>
  mockFetch((path) => (path === '/metrics/real' ? jsonResponse(real) : jsonResponse(METRICS)));

describe('Metrics', () => {
  it('avertissement synthetique, effectifs, FAR/FRR/EER, aucun seuil ni score, rien d\'invente', async () => {
    const fetchMock = metricsBackend();
    renderAs('admin', <Metrics />);
    expect(await screen.findByText(/Essais de test : 40 authentiques et 300 imposteurs/)).toBeInTheDocument();
    expect(calls(fetchMock).some((c) => c.url === '/api/metrics' && c.method === 'GET')).toBe(true);
    expect(screen.getByRole('note')).toHaveTextContent('Évaluation synthétique ; démonstrateur');
    expect(screen.getByText(/n'est pas une preuve de performance/)).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Visage 0 0 0/ })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Fusion \(visage \+ empreinte\) 0 0 0/ })).toBeInTheDocument();
    const text = document.body.textContent;
    expect(text).not.toMatch(/0\.9781|0\.9378|0\.9628|0\.9319|0\.7879|0\.9784|0\.8657|0\.36/);
    expect(text).toContain('Synthetic textures cannot establish');
  });

  it('bloc reel : deux modalites, pourcentages, pas de ligne fusion', async () => {
    const fetchMock = metricsBackend();
    renderAs('admin', <Metrics />);
    expect(
      await screen.findByRole('heading', { name: 'Résultats réels (données publiques)' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Visage 4\.00 % 15\.00 % 13\.67 %/ })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Empreinte 1\.40 % 6\.25 % 4\.17 %/ })).toBeInTheDocument();
    expect(screen.getByText(/Aucune fusion n'est affichée/)).toBeInTheDocument();
    expect(screen.getByText(/FAR fusion ≤ 1\.40 % et\s+FRR fusion ≥ 15\.00 %/)).toBeInTheDocument();
    expect(calls(fetchMock).some((c) => c.url === '/api/metrics/real')).toBe(true);
  });

  it('bloc reel indisponible : masque, la table synthetique reste', async () => {
    mockFetch((path) => (path === '/metrics/real'
      ? jsonResponse({ detail: { code: 'not_found', message: 'x' } }, { status: 404 })
      : jsonResponse(METRICS)));
    renderAs('admin', <Metrics />);
    expect(await screen.findByText(/Essais de test/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Résultats réels (données publiques)' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Accès refusé' })).not.toBeInTheDocument();
  });

  it('sans test_trials ni test_results : rien n\'est invente', async () => {
    mockFetch(() => jsonResponse({ status: 'x' }));
    renderAs('admin', <Metrics />);
    expect(await screen.findByText(/Aucun résultat de test disponible/)).toBeInTheDocument();
    expect(screen.queryByText(/Essais de test/)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Résultats réels (données publiques)' })).not.toBeInTheDocument();
  });

  it('403 : ecran Acces refuse', async () => {
    mockFetch(denied);
    renderAs('admin', <Metrics />);
    expect(await screen.findByRole('heading', { name: 'Accès refusé' })).toBeInTheDocument();
  });

  it('404 metrics_unavailable : message propre', async () => {
    mockFetch(() => jsonResponse({ detail: { code: 'metrics_unavailable', message: 'x' } }, { status: 404 }));
    renderAs('admin', <Metrics />);
    expect(await screen.findByRole('alert')).toHaveTextContent('désactivées');
    expect(screen.getByRole('note')).toBeInTheDocument();
  });
});
