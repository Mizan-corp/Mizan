import { useContext, useEffect, useState } from "react";
import { UNSAFE_NavigationContext } from "react-router-dom";

type Go = () => void;
type Step = (...args: unknown[]) => void;
interface History { push: Step; replace: Step }

// A browser tells a window's listeners in the order they were added, so to hear Back before the router
// does, this one has to be there before the router: App.tsx loads this file for that.
let heard: ((e: PopStateEvent) => void) | null = null;
window.addEventListener("popstate", (e) => heard?.(e));

/** While `unsaved`, whatever would leave the page (a link, a shortcut, Back, closing the tab) waits:
 * `waiting` is then true, until the person stays or leaves. The app's router has no blocker of its own
 * (React Router's needs a data router), so this stands between the app and the browser's history. */
export function useLeaving(unsaved: boolean) {
  const history = useContext(UNSAFE_NavigationContext).navigator as unknown as History;
  const [held, setHeld] = useState<Go | null>(null);
  const [going, setGoing] = useState(false);

  useEffect(() => {
    if (!unsaved) return;
    const { push, replace } = history;
    const hold = (go: Step): Step => (...args) => {
      const to = args[0] as { pathname?: string } | string;
      const path = typeof to === "string" ? to.split(/[?#]/)[0] : to.pathname;
      if (!path || path === window.location.pathname) go(...args);
      else setHeld(() => () => go(...args));
    };
    history.push = hold(push.bind(history));
    history.replace = hold(replace.bind(history));

    // Back and Forward have already changed the address when they are heard: put it back, and wait.
    const here: number = window.history.state?.idx ?? 0;
    let returning = false;
    heard = (e) => {
      const by = (e.state?.idx ?? 0) - here;
      if (!returning && !by) return;
      e.stopImmediatePropagation();
      if (returning) { returning = false; return; }
      returning = true;
      window.history.go(-by);
      setHeld(() => () => window.history.go(by));
    };
    const closing = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", closing);
    return () => {
      history.push = push;
      history.replace = replace;
      heard = null;
      window.removeEventListener("beforeunload", closing);
    };
  }, [unsaved, history]);

  // Once nothing is unsaved any more (it was saved, or let go), the way is open.
  useEffect(() => {
    if (!going || unsaved || !held) return;
    setGoing(false);
    setHeld(null);
    held();
  }, [going, unsaved, held]);

  return {
    waiting: !!held && !going,
    stay: () => { setGoing(false); setHeld(null); },
    /** Go as soon as nothing is unsaved: call it, then save or let go. */
    leave: () => setGoing(true),
  };
}
