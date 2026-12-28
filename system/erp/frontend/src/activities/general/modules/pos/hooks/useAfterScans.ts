import { useEffect, useRef, useState } from "react";

/**
 * Paying for the cart, or holding it, waits for the scans still being looked up. Without that the last product is
 * left out of the sale, and lands in the next customer's cart when the answer comes.
 * If one of them adds nothing, what was asked for doesn't happen: the cashier reads why first, and asks again.
 */
export function useAfterScans<T>(run: (next: T) => void) {
  const lookingUp = useRef(0);
  const [next, setNext] = useState<{ what: T } | null>(null);
  const [, answered] = useState(0);

  // With the cart that has the last scan in it, so after the render that put it there.
  useEffect(() => {
    if (!next || lookingUp.current) return;
    setNext(null);
    run(next.what);
  });

  return {
    waiting: !!next,
    /** `scan` says whether it added its product. */
    async scanning(scan: () => Promise<boolean>) {
      lookingUp.current += 1;
      const added = await scan().catch(() => false);
      lookingUp.current -= 1;
      if (!added) setNext(null);
      answered((n) => n + 1);
    },
    after(what: T) {
      if (lookingUp.current) setNext({ what });
      else run(what);
    },
  };
}
