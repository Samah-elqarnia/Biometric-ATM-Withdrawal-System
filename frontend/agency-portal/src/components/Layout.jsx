import { NavLink, Outlet } from 'react-router-dom';
import { useSession } from '../context/SessionContext.jsx';
import { ROLE_LABELS, menuFor } from '../utils/rbac.js';
import { formatDate } from '../utils/format.js';

export default function Layout() {
  const { user, expiresAt, logout } = useSession();
  const items = menuFor(user.role);
  return (
    <>
      <header className="topbar">
        <strong>Portail agence</strong>
        <span className="banner">Prototype : données fictives, biométrie synthétique</span>
        <span className="who">
          {user.username} ({ROLE_LABELS[user.role] || user.role}) - session jusqu'à {formatDate(expiresAt)}
        </span>
        <button type="button" className="secondary" onClick={logout}>Se déconnecter</button>
      </header>
      <nav className="menu" aria-label="Navigation principale">
        {items.map((item) => (
          <NavLink key={item.key} to={item.path}>{item.label}</NavLink>
        ))}
      </nav>
      <main className="content">
        <Outlet />
      </main>
    </>
  );
}
