import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, isUnreachable } from "@/lib/api";
import { newLocalId as uuid } from "@app/lib/offline";
import { type Choice, printApi, type Turn } from "./api";
import { printPaper } from "./printPaper";

const EVERY = 3000;
/** A browser that prints by itself is done at once; one that opens its window stops here until somebody presses. */
const BY_HAND = 1500;

/** This device's own number, kept in the browser. */
export function device(): string {
  const kept = localStorage.getItem("mizan.print.device");
  if (kept) return kept;
  const made = uuid();
  localStorage.setItem("mizan.print.device", made);
  return made;
}

const choiceKey = (shop: string) => `mizan.print.choice|${shop}`;
export function keptChoice(shop: string): Choice | null {
  try { return JSON.parse(localStorage.getItem(choiceKey(shop)) ?? "null") as Choice | null; } catch { return null; }
}
export const keepChoice = (shop: string, choice: Choice) => localStorage.setItem(choiceKey(shop), JSON.stringify(choice));

export interface Station {
  turn: Turn | null;
  /** The paper given to the printer now. */
  printing: string | null;
  /** The last one waited in a window for somebody to press Print. */
  byHand: boolean;
  /** There is no connection. */
  cut: boolean;
  /** What the server refused with. */
  refused: string | null;
  take: () => void;
  ask: () => void;
}

/** While there is a choice, this page prints its places' papers, one at a time, and says with each question what it printed. */
export function useStation(choice: Choice | null, onPrinted: () => void): Station {
  const [turn, setTurn] = useState<Turn | null>(null);
  const [printing, setPrinting] = useState<string | null>(null);
  const [byHand, setByHand] = useState(false);
  const [cut, setCut] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const now = useRef({ choice, onPrinted, take: false, ask: () => {} });
  now.current.choice = choice;
  now.current.onPrinted = onPrinted;
  const where = choice && [choice.branch_id, ...choice.places].join("|");

  useEffect(() => {
    if (!where) return;
    const page = uuid(), own = device();
    let on = true, start = true, busy = false, timer: ReturnType<typeof setTimeout> | undefined;
    let printed: { id: string; times: number }[] = [];
    const ask = async () => {
      if (busy || !on) return;
      busy = true;
      clearTimeout(timer);
      let next = EVERY;
      const { take } = now.current, said = printed;
      try {
        const got = await printApi.turn(now.current.choice!, { device: own, page, start, take, printed: said });
        if (!on) return;
        start = false;
        if (take) now.current.take = false;
        printed = [];
        setCut(false); setRefused(null); setTurn(got);
        if (said.length) now.current.onPrinted();
        if (got.paper) {
          setPrinting(got.paper.title);
          await new Promise((painted) => setTimeout(painted, 50)); // what the page says stays on it while a print window is open
          const held = await printPaper(got.paper.html);
          printed = [{ id: got.paper.id, times: got.paper.times }];
          if (on) { setByHand(held > BY_HAND); setPrinting(null); }
          next = 0;
        }
      } catch (e) {
        if (!on) return;
        const none = isUnreachable(e);
        setCut(none);
        setRefused(none ? null : e instanceof ApiError ? e.message : String(e));
      } finally {
        busy = false;
        if (on) timer = setTimeout(ask, next);
      }
    };
    now.current.ask = () => void ask();
    void ask();

    const leave = () => void printApi.leave(page).catch(() => undefined);
    // A tablet that goes to sleep prints nothing.
    let lock: WakeLockSentinel | undefined;
    const awake = () => {
      if (document.visibilityState !== "visible") return;
      void navigator.wakeLock?.request("screen").then((l) => { if (on) lock = l; else void l.release(); }).catch(() => undefined);
    };
    awake();
    addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", awake);
    return () => {
      on = false;
      clearTimeout(timer);
      removeEventListener("pagehide", leave);
      document.removeEventListener("visibilitychange", awake);
      void lock?.release();
      leave();
      setTurn(null); setPrinting(null); setCut(false); setRefused(null);
    };
  }, [where]);

  const ask = useCallback(() => now.current.ask(), []);
  const take = useCallback(() => { now.current.take = true; now.current.ask(); }, []);
  return { turn, printing, byHand, cut, refused, take, ask };
}
