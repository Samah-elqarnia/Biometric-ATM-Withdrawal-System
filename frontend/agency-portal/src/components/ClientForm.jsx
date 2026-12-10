const TEXT_FIELDS = [
  { name: 'last_name', label: 'Nom', autoComplete: 'off', maxLength: 100 },
  { name: 'first_name', label: 'Prénom', autoComplete: 'off', maxLength: 100 },
  { name: 'cnie', label: 'CNIE', autoComplete: 'off', maxLength: 30 },
  { name: 'phone', label: 'Téléphone', autoComplete: 'off', maxLength: 30, type: 'tel' },
  { name: 'email', label: 'E-mail', autoComplete: 'off', maxLength: 255, type: 'email' },
];

export default function ClientForm({ value, onChange, errors = {}, disabled = false }) {
  const set = (name, next) => onChange({ ...value, [name]: next });
  return (
    <>
      {TEXT_FIELDS.map((field) => (
        <div className="field" key={field.name}>
          <label htmlFor={`f-${field.name}`}>{field.label}</label>
          <input
            id={`f-${field.name}`}
            name={field.name}
            type={field.type || 'text'}
            value={value[field.name]}
            maxLength={field.maxLength}
            autoComplete={field.autoComplete}
            disabled={disabled}
            onChange={(event) => set(field.name, event.target.value)}
          />
          {errors[field.name] ? <div className="field-error" role="alert">{errors[field.name]}</div> : null}
        </div>
      ))}

      <section className="info" aria-labelledby="info-title">
        <h2 id="info-title">Information du client (prototype, données fictives)</h2>
        <ul>
          <li>
            <strong>Finalité</strong> : permettre des retraits d'espèces sans carte, par authentification
            biométrique, dans ce prototype académique. Les clients, comptes et soldes sont fictifs.
          </li>
          <li>
            <strong>Deux modalités biométriques</strong> : le visage et l'empreinte digitale sont utilisés
            ensemble. La biométrie de ce prototype est synthétique (aucun modèle de reconnaissance réel).
          </li>
          <li>
            <strong>Protection</strong> : seuls des gabarits chiffrés sont enregistrés. Aucune conservation
            des images brutes n'est prévue par l'application.
          </li>
          <li>
            <strong>Parcours alternatif</strong> : en cas d'échec biométrique ou de refus, un retrait de
            secours est possible à l'agence, avec vérification de la CNIE et approbation d'un superviseur.
          </li>
          <li>
            <strong>Vos droits</strong> : demandes à adresser à l'agence. La suppression du client efface vos gabarits biométriques et
            votre secret TOTP, et votre identité civile est anonymisée (nom, CNIE, téléphone, e-mail). Les
            entrées du journal d'audit sont conservées, sans donnée personnelle. La mise à jour remplace vos
            gabarits ; la rectification de l'identité civile n'est pas implémentée dans ce prototype.
          </li>
        </ul>
      </section>

      <div className="field checkbox">
        <label>
          <input
            type="checkbox"
            name="consent"
            checked={value.consent === true}
            disabled={disabled}
            onChange={(event) => set('consent', event.target.checked)}
          />{' '}
          Le client a lu ces informations et consent explicitement au traitement de ses données
          biométriques.
        </label>
        {errors.consent ? <div className="field-error" role="alert">{errors.consent}</div> : null}
      </div>
      <div className="field checkbox">
        <label>
          <input
            type="checkbox"
            name="cnieVerified"
            checked={value.cnieVerified === true}
            disabled={disabled}
            onChange={(event) => set('cnieVerified', event.target.checked)}
          />{' '}
          J'ai vérifié la CNIE du client.
        </label>
        {errors.cnieVerified ? <div className="field-error" role="alert">{errors.cnieVerified}</div> : null}
      </div>
    </>
  );
}
