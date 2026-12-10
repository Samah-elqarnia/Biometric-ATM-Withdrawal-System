import { useEffect, useRef, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useSession } from '../context/SessionContext.jsx';
import ErrorNotice from '../components/ErrorNotice.jsx';
import { createSingleFlight } from '../utils/singleFlight.js';
import { homePathFor } from '../utils/rbac.js';

export default function Login() {
  const { user, notice, login } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [waitUntil, setWaitUntil] = useState(0);
  const [now, setNow] = useState(Date.now());
  const flight = useRef(createSingleFlight());

  useEffect(() => {
    if (!waitUntil) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [waitUntil]);

  if (user) return <Navigate to={homePathFor(user.role)} replace />;

  const remaining = Math.max(0, Math.ceil((waitUntil - now) / 1000));

  async function submit(event) {
    event.preventDefault();
    if (remaining > 0) return;
    await flight.current.run(async () => {
      setBusy(true);
      setError(null);
      try {
        await login(username.trim(), password);
      } catch (err) {
        setError(err);
        if (err && err.status === 429) {
          // Retry-After : defaut prudent de 60 s s'il est absent.
          setNow(Date.now());
          setWaitUntil(Date.now() + (err.retryAfter ?? 60) * 1000);
        }
      } finally {
        setPassword('');
        setBusy(false);
      }
    });
  }

  return (
    <main className="login">
      <h1>Portail agence</h1>
      <p className="banner">Prototype académique : données fictives, biométrie synthétique.</p>
      {notice ? <div className="notice notice-warn" role="status">{notice}</div> : null}
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="username">Identifiant</label>
          <input id="username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" maxLength={100} required />
        </div>
        <div className="field">
          <label htmlFor="password">Mot de passe</label>
          <input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" maxLength={256} required />
        </div>
        <ErrorNotice error={error} />
        {remaining > 0 ? <div className="notice notice-warn" role="status">Nouvelle tentative possible dans {remaining} s.</div> : null}
        <button type="submit" disabled={busy || remaining > 0}>{busy ? 'Connexion…' : 'Se connecter'}</button>
      </form>
    </main>
  );
}
