import { useEffect, useRef } from "react";

/**
 * What is scanned before the till knows its branch waits for it, and is then answered one at a time, as it was scanned.
 * Once those have their answers nothing waits for anything: each scan is looked up as it comes.
 */
export function useInTurn(open: boolean) {
  const opened = useRef<{ when: Promise<void>; now: () => void }>(null);
  if (!opened.current) {
    let now = () => {};
    opened.current = { when: new Promise<void>((done) => { now = done; }), now };
  }
  const last = useRef<Promise<unknown>>(null);
  useEffect(() => { if (open) opened.current!.now(); }, [open]);

  return function inTurn<T>(run: () => Promise<T>): Promise<T> {
    if (open && !last.current) return run();
    const answer = (last.current ?? opened.current!.when).then(run);
    const over = answer.then(() => undefined, () => undefined).then(() => { if (last.current === over) last.current = null; });
    last.current = over;
    return answer;
  };
}
