import { useEffect, useRef, useState } from "react";
import type { Issue } from "../money";

/** A form whose button stays on: pressed too early, it says under each box what is missing and goes to the first.
 * It starts again quiet for another `subject` (the shift). */
export function useIssues<K extends string>(issues: Record<K, Issue | null>, subject?: string) {
  const [asked, setAsked] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => setAsked(false), [subject]);
  return {
    form,
    said: (k: K): string | null => (asked || issues[k]?.now ? issues[k]?.text ?? null : null),
    ready(): boolean {
      if (!Object.values(issues).some(Boolean)) return true;
      setAsked(true);
      requestAnimationFrame(() => form.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      return false;
    },
    reset: () => setAsked(false),
  };
}
