import { useSyncExternalStore } from "react";

/** A keyboard is likely: a wide screen with a mouse. */
const KEYBOARD = "(min-width: 1024px) and (pointer: fine)";
const media = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(KEYBOARD) : null);

/** Whether to name keys («[F2]») on the screen: not on touch or narrow screens. */
export function useHasKeys(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const m = media();
      m?.addEventListener("change", changed);
      return () => m?.removeEventListener("change", changed);
    },
    () => media()?.matches ?? true,
  );
}
