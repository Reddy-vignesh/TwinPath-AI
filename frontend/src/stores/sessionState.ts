// Session boundaries invalidate outstanding writes as well as cached values.
let epoch = 0;
const listeners = new Set<() => void>();
export const sessionEpoch = () => epoch;
export function resetSessionData() {
  epoch++;
  for (const reset of listeners) reset();
}
export function onSessionReset(reset: () => void) {
  listeners.add(reset);
  return () => listeners.delete(reset);
}
export function sessionCommit<T extends (...args: any[]) => void>(commit: T): T {
  const started = epoch;
  return ((...args: Parameters<T>) => {
    if (started === epoch) commit(...args);
  }) as T;
}
