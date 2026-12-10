import { useCallback, useEffect, useRef, useState } from 'react';

export const DEFAULT_RETRY_SECONDS = 10;

// Compte a rebours local (Retry-After) : `remaining` > 0 => action bloquee.
export function useCountdown() {
  const [deadline, setDeadline] = useState(null);
  const [remaining, setRemaining] = useState(0);
  const timer = useRef(null);

  useEffect(() => {
    if (deadline == null) return undefined;
    const tick = () => {
      const left = Math.ceil((deadline - Date.now()) / 1000);
      if (left <= 0) {
        setRemaining(0);
        setDeadline(null);
      } else {
        setRemaining(left);
      }
    };
    tick();
    timer.current = setInterval(tick, 1000);
    return () => clearInterval(timer.current);
  }, [deadline]);

  const start = useCallback((seconds) => {
    const value = Number.isInteger(seconds) && seconds >= 0 ? seconds : DEFAULT_RETRY_SECONDS;
    setDeadline(Date.now() + value * 1000);
    setRemaining(value);
  }, []);

  return { remaining, start };
}
