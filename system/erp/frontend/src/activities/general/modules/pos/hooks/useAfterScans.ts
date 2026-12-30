import { useEffect, useRef, useState } from "react";

/**
 * Paying for the cart, or holding it, waits for the scans still being looked up. Without that the last product is
 * left out of the sale, and lands in the next customer's cart when the answer comes.
 * If one of them adds nothing, what was asked for doesn't happen: the cashier reads why first, and asks again.
 * Clearing the cart drops them instead: they were scanned into what is being thrown away.
 */
export function useAfterScans<T>(run: (next: T) => void) {
  const lookingUp = useRef(0);
  const cart = useRef(0); // which one: the count goes up as each is cleared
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
    /** Whether a scan's answer is still on its way: a cart that looks empty may be about to have it. */
    lookingUp: () => lookingUp.current > 0,
    /** `scan` says whether it added its product, and adds nothing once `dropped`. */
    async scanning(scan: (dropped: () => boolean) => Promise<boolean>) {
      const into = cart.current;
      const dropped = () => cart.current !== into;
      lookingUp.current += 1;
      const added = await scan(dropped).catch(() => false);
      if (dropped()) return;
      lookingUp.current -= 1;
      if (!added) setNext(null);
      answered((n) => n + 1);
    },
    /** Now, or once the scans have their answers: always with the cart as it is by then. */
    after: (what: T) => setNext({ what }),
    drop() {
      cart.current += 1;
      lookingUp.current = 0;
      setNext(null);
    },
  };
}
