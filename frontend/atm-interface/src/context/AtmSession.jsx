import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { ApiError } from '../services/api.js';
import { requestChallenge, verifyBiometrics, verifyTotp } from '../services/authenticationService.js';
import { authorizeWithdrawal, newIdempotencyKey } from '../services/withdrawalService.js';
import { normalizeIdentifier } from '../utils/identity.js';
import { createSingleFlight } from '../utils/singleFlight.js';
import { classifyFailure, initialState, reducer, STEPS } from './sessionMachine.js';

// Inactivite : retour a l'accueil et effacement apres 120 s ; avertissement les 30 dernieres secondes.
export const INACTIVITY_MS = 120_000;
export const WARNING_SECONDS = 30;
const ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'touchstart', 'input', 'change'];

const CHALLENGE_STEPS = [STEPS.BIOMETRIC, STEPS.TOTP, STEPS.CONFIRM];

const AtmSessionContext = createContext(null);

export function useAtmSession() {
  const value = useContext(AtmSessionContext);
  if (!value) throw new Error('AtmSessionProvider manquant');
  return value;
}

const STALE = { ok: false, stale: true };
const IGNORED = { ok: false, ignored: true };

export function AtmSessionProvider({ children, inactivityMs = INACTIVITY_MS }) {
  const [state, dispatch] = useReducer(reducer, undefined, () => initialState());
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [activity, bump] = useReducer((n) => n + 1, 0);

  const stateRef = useRef(state);
  stateRef.current = state;
  const epochRef = useRef(0);
  const flightRef = useRef(createSingleFlight());
  const lastActivity = useRef(Date.now());

  // Toute remise a zero invalide les reponses en vol (epoch) et libere le verrou
  // d'envoi : une reponse tardive ne peut pas repeupler une session terminee.
  const reset = useCallback((notice = null) => {
    epochRef.current += 1;
    flightRef.current = createSingleFlight();
    setBusy(false);
    dispatch({ type: 'RESET', notice });
  }, []);

  // Garde d'envoi : un seul appel a la fois (verrou synchrone + bouton desactive).
  const submit = useCallback(async (task) => {
    const flight = flightRef.current;
    if (flight.busy) return IGNORED;
    const epoch = epochRef.current;
    setBusy(true);
    try {
      const outcome = await flight.run(() => task(epoch));
      return outcome ?? IGNORED;
    } finally {
      if (epoch === epochRef.current) setBusy(false);
    }
  }, []);

  const touch = useCallback(() => { lastActivity.current = Date.now(); }, []);

  useEffect(() => { touch(); }, [state, touch]);

  useEffect(() => {
    // Une activite repousse l'echeance et fait disparaitre l'avertissement sans attendre le prochain tic.
    // Pour input/change, le rafraichissement est differe : une mise a jour React declenchee en phase de capture
    // serait rendue AVANT le gestionnaire onChange de l'<input> et lui ferait relire une valeur remise a zero
    // (saisie perdue). Les autres evenements (clavier, pointeur) restent traites immediatement.
    const onActivity = (event) => {
      touch();
      const refresh = () => { setNow(lastActivity.current); bump(); };
      if (event && (event.type === 'input' || event.type === 'change')) setTimeout(refresh, 0);
      else refresh();
    };
    ACTIVITY_EVENTS.forEach((name) => window.addEventListener(name, onActivity, true));
    return () => ACTIVITY_EVENTS.forEach((name) => window.removeEventListener(name, onActivity, true));
  }, [touch]);

  // Minuteur local unique : inactivite et expiration du defi (expires_at du serveur).
  useEffect(() => {
    if (state.step === STEPS.HOME) return undefined;
    const id = setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (flightRef.current.busy) { // une requete est en vol : le serveur tranche, on ne coupe pas
        lastActivity.current = current;
        return;
      }
      const s = stateRef.current;
      if (s.step === STEPS.RESULT) {
        // Resultat normal : retour accueil silencieux (pas de « fermee pour inactivite »).
        // Un resultat incertain n'est jamais efface seul : l'instruction « voir l'agence » reste.
        if (s.result?.kind !== 'uncertain' && current - lastActivity.current >= inactivityMs) reset(null);
      } else if (current - lastActivity.current >= inactivityMs) {
        reset('inactivity');
      } else if (CHALLENGE_STEPS.includes(s.step) && s.challenge && current >= s.challenge.expiresAt) {
        // Le serveur applique aussi le delai du defi a /withdrawals/authorize.
        reset('challenge_expired');
      }
    }, 1000);
    return () => clearInterval(id);
  }, [state.step, inactivityMs, reset]);

  // --- Actions -------------------------------------------------------------

  const failure = useCallback((phase, error, epoch) => {
    if (epoch !== epochRef.current) return STALE;
    const decision = classifyFailure(phase, error);
    if (decision.type === 'result') {
      dispatch({ type: 'RESULT', kind: decision.kind, code: decision.code, noDebit: decision.noDebit });
    } else if (decision.type === 'require_totp') {
      dispatch({ type: 'REQUIRE_TOTP' });
    }
    return { ok: false, error, ended: decision.type !== 'stay' };
  }, []);

  const actions = useMemo(() => ({
    start: () => dispatch({ type: 'START' }),
    submitIdentifier: (input) => {
      const identifier = normalizeIdentifier(input);
      if (!identifier) return false;
      dispatch({ type: 'SUBMIT_IDENTIFIER', identifier });
      return true;
    },
    chooseOperation: () => dispatch({ type: 'CHOOSE_OPERATION' }),
    back: () => dispatch({ type: 'BACK' }),
    gotoIdentify: () => dispatch({ type: 'GOTO_IDENTIFY' }),
    setFace: (file) => dispatch({ type: 'SET_FACE', file }),
    setFingerprint: (file) => dispatch({ type: 'SET_FINGERPRINT', file }),
    changeAmount: () => dispatch({ type: 'CHANGE_AMOUNT' }),
    cancel: () => reset(null),
    goHome: () => reset(null),

    // POST /auth/challenge : le montant est fige des que le defi existe.
    startChallenge: (amountInput) => submit(async (epoch) => {
      const s = stateRef.current;
      if (s.step !== STEPS.AMOUNT || !s.identifier) return IGNORED;
      try {
        // La cle est generee AVANT le defi : sans crypto.randomUUID (contexte non securise),
        // on echoue ici, sans appel reseau ni defi cree pour rien.
        const idempotencyKey = newIdempotencyKey(); // une cle par tentative de retrait
        const challenge = await requestChallenge(s.identifier, amountInput);
        if (epoch !== epochRef.current) return STALE;
        dispatch({ type: 'CHALLENGE_ISSUED', challenge, idempotencyKey });
        return { ok: true };
      } catch (error) {
        return failure('challenge', error, epoch);
      }
    }),

    // POST /verify : la decision vient du backend, rien n'est decide ici.
    submitBiometrics: () => submit(async (epoch) => {
      const s = stateRef.current;
      if (s.step !== STEPS.BIOMETRIC || !s.challenge || !s.face || !s.fingerprint) return IGNORED;
      try {
        const out = await verifyBiometrics({
          clientId: s.challenge.clientId, challengeId: s.challenge.challengeId,
          face: s.face, fingerprint: s.fingerprint,
        });
        if (epoch !== epochRef.current) return STALE;
        if (out.decision === 'accepted' && out.verificationId) {
          dispatch({ type: 'BIOMETRIC_ACCEPTED', verificationId: out.verificationId, totpRequired: out.totpRequired });
        } else if (out.decision === 'rejected') {
          dispatch({ type: 'RESULT', kind: 'rejected' });
        } else { // decision inconnue : on ne devine pas, on ferme
          dispatch({ type: 'RESULT', kind: 'refused', code: 'invalid_response', noDebit: true });
        }
        return { ok: true };
      } catch (error) {
        const outcome = failure('verify', error, epoch);
        // Les images ne survivent pas a une reponse du serveur (acceptation, refus ou erreur).
        if (epoch === epochRef.current) dispatch({ type: 'CLEAR_IMAGES' });
        return outcome;
      }
    }),

    // POST /auth/totp/verify : le code n'est jamais conserve.
    submitTotp: (code) => submit(async (epoch) => {
      const s = stateRef.current;
      if (s.step !== STEPS.TOTP || !s.verification || !/^\d{6}$/.test(code)) return IGNORED;
      try {
        await verifyTotp(s.verification.sessionId, code);
        if (epoch !== epochRef.current) return STALE;
        dispatch({ type: 'TOTP_VERIFIED' });
        return { ok: true };
      } catch (error) {
        return failure('totp', error, epoch);
      }
    }),

    // POST /withdrawals/authorize : action explicite de l'utilisateur, jamais automatique.
    // `again` : reprise volontaire d'un resultat incertain, avec la MEME cle d'idempotence.
    authorize: (again = false) => submit(async (epoch) => {
      const s = stateRef.current;
      let source;
      if (again) {
        if (s.step !== STEPS.RESULT || s.result?.kind !== 'uncertain' || !s.pending) return IGNORED;
        source = s.pending;
      } else {
        if (s.step !== STEPS.CONFIRM) return IGNORED;
        source = { challenge: s.challenge, verification: s.verification, idempotencyKey: s.idempotencyKey };
      }
      const { challenge, verification, idempotencyKey } = source;
      if (!challenge || !verification || !idempotencyKey) return IGNORED;
      if (verification.totpRequired && !verification.totpVerified) return IGNORED; // aucun contournement du TOTP
      try {
        const out = await authorizeWithdrawal({
          clientId: challenge.clientId, accountId: challenge.accountId, amount: challenge.amount,
          challengeId: challenge.challengeId, sessionId: verification.sessionId, idempotencyKey,
        });
        if (epoch !== epochRef.current) return STALE;
        dispatch({ type: 'RESULT', kind: 'success', amount: out.amount });
        return { ok: true };
      } catch (error) {
        return failure('authorize', error instanceof ApiError ? error : new ApiError({ code: 'network_error' }), epoch);
      }
    }),
  }), [reset, submit, failure]);

  const idleSeconds = Math.ceil((inactivityMs - (now - lastActivity.current)) / 1000);
  const warning = state.step !== STEPS.HOME && state.step !== STEPS.RESULT && !busy && idleSeconds <= WARNING_SECONDS
    ? Math.max(0, idleSeconds) : null;

  const value = useMemo(() => ({ state, busy, now, warning, ...actions }), [state, busy, now, warning, actions, activity]);
  return <AtmSessionContext.Provider value={value}>{children}</AtmSessionContext.Provider>;
}
