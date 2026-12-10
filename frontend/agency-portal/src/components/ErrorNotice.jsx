import { errorText, retryAfterText } from '../utils/errors.js';

// Affiche une erreur d'API à partir de son `code` (jamais de son `message`).
export default function ErrorNotice({ error }) {
  if (!error) return null;
  return (
    <div className="notice notice-error" role="alert">
      {errorText(error)}
      {error.status === 429 ? retryAfterText(error.retryAfter) : ''}
      {error.code ? <span className="code"> (code : {error.serverCode || error.code})</span> : null}
    </div>
  );
}
