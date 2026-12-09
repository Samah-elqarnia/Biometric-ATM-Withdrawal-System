export default function ConfirmDialog({ title, children, confirmLabel = 'Confirmer', busy = false, onConfirm, onCancel }) {
  return (
    <div className="overlay">
      <div className="dialog" role="dialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        <div>{children}</div>
        <div className="actions">
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
            Annuler
          </button>
          <button type="button" className="danger" onClick={onConfirm} disabled={busy}>
            {busy ? 'En cours…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
