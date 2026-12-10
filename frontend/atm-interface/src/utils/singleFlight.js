// Anti double soumission : tant qu'une opération est en cours, run() ignore
// les nouveaux appels (garde synchrone, valable même avant le nouveau rendu).
export function createSingleFlight() {
  let busy = false;
  return {
    get busy() {
      return busy;
    },
    async run(task) {
      if (busy) return undefined;
      busy = true;
      try {
        return await task();
      } finally {
        busy = false;
      }
    },
  };
}
