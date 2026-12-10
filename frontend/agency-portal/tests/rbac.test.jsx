import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { SessionContext } from '../src/context/SessionContext.jsx';
import RequireRole from '../src/components/RequireRole.jsx';
import { ROLES, ROUTES, canAccess, canManageLifecycle, canStartFallback, homePathFor, menuFor } from '../src/utils/rbac.js';

// Attendu : security/authorization/roles.py (lecture du code, pas de la doc).
const EXPECTED = {
  agent: ['dashboard', 'clients', 'clientDetails', 'registration', 'biometric', 'fallback'],
  supervisor: ['clients', 'clientDetails', 'registration', 'biometric'],
  auditor: ['audit'],
  admin: ['metrics'],
};

function renderGuarded(role, routeKey) {
  const value = role ? { user: { id: '1', username: 'u', role } } : { user: null };
  return render(
    <SessionContext.Provider value={value}>
      <MemoryRouter initialEntries={['/cible']}>
        <Routes>
          <Route path="/login" element={<p>PAGE-CONNEXION</p>} />
          <Route path="/cible" element={<RequireRole routeKey={routeKey}><p>CONTENU-PROTEGE</p></RequireRole>} />
        </Routes>
      </MemoryRouter>
    </SessionContext.Provider>,
  );
}

describe('garde de roles', () => {
  for (const role of ROLES) {
    it(`${role} voit uniquement ses routes`, () => {
      const allowed = Object.keys(ROUTES).filter((key) => canAccess(role, key));
      expect(allowed.sort()).toEqual([...EXPECTED[role]].sort());
    });
  }

  it('rendu : chaque role x chaque route', () => {
    for (const role of ROLES) {
      for (const key of Object.keys(ROUTES)) {
        const { unmount } = renderGuarded(role, key);
        if (EXPECTED[role].includes(key)) {
          expect(screen.getByText('CONTENU-PROTEGE')).toBeInTheDocument();
        } else {
          expect(screen.queryByText('CONTENU-PROTEGE')).not.toBeInTheDocument();
          expect(screen.getByRole('alert')).toHaveTextContent('Accès refusé');
        }
        unmount();
      }
    }
  });

  it('non connecte : redirection vers la connexion', () => {
    renderGuarded(null, 'dashboard');
    expect(screen.getByText('PAGE-CONNEXION')).toBeInTheDocument();
  });

  it('role inconnu : rien', () => {
    expect(Object.keys(ROUTES).some((key) => canAccess('client', key))).toBe(false);
    expect(menuFor('client')).toEqual([]);
  });

  it('menus : pas de route cachee, accueil par role', () => {
    expect(menuFor('auditor').map((m) => m.path)).toEqual(['/audit']);
    expect(menuFor('admin').map((m) => m.path)).toEqual(['/metriques']);
    expect(menuFor('supervisor').map((m) => m.path)).toEqual(['/clients', '/enrolement']);
    expect(homePathFor('agent')).toBe('/dashboard');
    expect(homePathFor('supervisor')).toBe('/clients');
  });
});

// Lit la matrice reelle du backend (security/authorization/roles.py) : le portail ne doit
// jamais proposer un ecran a un role qui n'a pas la permission correspondante. Si ce
// fichier change de forme (frozenset({...}) par Role.X), ce test casse volontairement.
const ROLES_PY = resolve(process.cwd(), '../../security/authorization/roles.py');
function backendMatrix() {
  const text = readFileSync(ROLES_PY, 'utf8');
  const matrix = {};
  for (const m of text.matchAll(/Role\.(\w+):\s*frozenset\(\{([^}]*)\}\)/g)) {
    matrix[m[1].toLowerCase()] = [...m[2].matchAll(/Permission\.(\w+)/g)].map((p) => p[1].toLowerCase());
  }
  return matrix;
}
const holders = (matrix, permission) => ROLES.filter((r) => (matrix[r] || []).includes(permission)).sort();

describe('portail contre security/authorization/roles.py', () => {
  const matrix = backendMatrix();
  // Permission(s) exigee(s) par route : voir les routeurs backend.
  const REQUIRED = {
    clients: 'view_clients', clientDetails: 'view_clients', registration: 'enroll_client', biometric: 'enroll_client',
    fallback: 'execute_alternative', audit: 'view_audit', metrics: 'view_metrics', dashboard: 'view_clients',
  };

  it('la matrice est bien lue (4 roles, permissions non vides)', () => {
    expect(Object.keys(matrix).sort()).toEqual([...ROLES].sort());
    for (const role of ROLES) expect(matrix[role].length).toBeGreaterThan(0);
  });

  it('aucun ecran n\'est ouvert a un role sans la permission backend', () => {
    for (const [key, permission] of Object.entries(REQUIRED)) {
      const allowedByBackend = holders(matrix, permission);
      for (const role of ROLES) {
        if (canAccess(role, key)) expect(allowedByBackend, `${role} -> ${key}`).toContain(role);
      }
    }
  });

  it('hors tableau de bord (choix d\'affichage : agent seul), les ecrans suivent exactement la permission', () => {
    for (const [key, permission] of Object.entries(REQUIRED)) {
      if (key === 'dashboard') continue;
      const shown = ROLES.filter((r) => canAccess(r, key)).sort();
      expect(shown, key).toEqual(holders(matrix, permission));
    }
  });

  it('actions de la fiche client : cycle de vie = suspend_account et manage_templates ; secours = execute_alternative', () => {
    const lifecycle = ROLES.filter((r) => canManageLifecycle(r)).sort();
    expect(lifecycle).toEqual(holders(matrix, 'suspend_account'));
    expect(lifecycle).toEqual(holders(matrix, 'manage_templates'));
    expect(ROLES.filter((r) => canStartFallback(r)).sort()).toEqual(holders(matrix, 'execute_alternative'));
  });
});
