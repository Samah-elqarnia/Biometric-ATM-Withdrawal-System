import { useState } from 'react';
import { amountErrorMessage, formatAmount, normalizeAmount, PRESET_AMOUNTS } from '../utils/amount.js';

// Choix du montant : montants predefinis ou personnalise. Le composant remonte
// une chaine "NNN.NN" valide ou null ; aucun calcul numerique.
export default function AmountInput({ onChange, disabled = false }) {
  const [selected, setSelected] = useState(null);
  const [custom, setCustom] = useState('');
  const [error, setError] = useState(null);

  function pick(value) {
    setSelected(value);
    setCustom('');
    setError(null);
    onChange(value);
  }

  function typeCustom(event) {
    const text = event.target.value;
    setCustom(text);
    setSelected(null);
    if (text.trim() === '') {
      setError(null);
      onChange(null);
      return;
    }
    const { value, error: problem } = normalizeAmount(text);
    setError(problem);
    onChange(value);
  }

  return (
    <div className="amounts">
      <div className="amount-presets" role="group" aria-label="Montants proposés">
        {PRESET_AMOUNTS.map((value) => (
          <button
            key={value}
            type="button"
            className={selected === value ? 'preset selected' : 'preset'}
            aria-pressed={selected === value}
            disabled={disabled}
            onClick={() => pick(value)}
          >
            {formatAmount(value)}
          </button>
        ))}
      </div>
      <div className="field">
        <label htmlFor="custom-amount">Autre montant (DH)</label>
        <input
          id="custom-amount"
          inputMode="decimal"
          autoComplete="off"
          value={custom}
          onChange={typeCustom}
          disabled={disabled}
        />
        {error && <span className="field-error" role="alert">{amountErrorMessage(error)}</span>}
      </div>
    </div>
  );
}
