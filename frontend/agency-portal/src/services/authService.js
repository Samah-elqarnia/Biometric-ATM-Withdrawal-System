import { get, post, setToken, clearToken } from './api.js';

// Connexion de la session du portail : /auth/login puis /auth/me.
export async function login(username, password) {
  const token = await post('/auth/login', { username, password }, { auth: false });
  setToken(token.access_token);
  try {
    const me = await get('/auth/me');
    return { user: { id: me.user_id, username: me.username, role: me.role }, expiresAt: me.expires_at };
  } catch (error) {
    clearToken();
    throw error;
  }
}

export const me = () => get('/auth/me');

export const logout = () => post('/auth/logout');
