// Scans made while the count is still opening: kept in order, over a reload too, until the list can say what
// each one is.
import { useRef, useState } from "react";

interface Scan { code: string; sure: boolean }

function read(key: string): Scan[] {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "[]") as Scan[];
  } catch {
    return [];
  }
}

export function useEarlyScans(stocktake: string, user: string) {
  const key = `mizan.stocktake.early.${stocktake}.${user}`;
  const scans = useRef<Scan[]>(null);
  scans.current ??= read(key);
  const [, redraw] = useState(0);
  const set = (next: Scan[]) => {
    scans.current = next;
    try {
      if (next.length) sessionStorage.setItem(key, JSON.stringify(next));
      else sessionStorage.removeItem(key);
    } catch { /* a browser that keeps nothing still has them here */ }
    redraw((n) => n + 1);
  };
  return {
    waiting: scans.current.length,
    hold: (scan: Scan) => set([...scans.current!, scan]),
    /** Takes the first one out: it is the caller's from here. */
    next: () => {
      const [first, ...rest] = scans.current!;
      if (first) set(rest);
      return first;
    },
  };
}
