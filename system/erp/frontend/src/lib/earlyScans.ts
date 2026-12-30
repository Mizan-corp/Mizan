// Scans made on a counting page before the page itself is there: the app is still loading who the user is, his
// screens and the page's own code, and nothing else listens to the keys yet. Started by main.tsx, and by the
// page's route. The page takes them over once it is up (`takeEarlyScans`).
import { sound } from "@/lib/sound";
import { asCode, FORGET_MS, PAUSE_MS } from "./barcodeReader";

export interface EarlyScan { code: string; sure: boolean }

const KEY = "mizan.scans.early";
const counting = () => /\/inventory\/stocktakes\/[^/]+\/count\/?$/.test(window.location.pathname);

let scans: EarlyScan[] = [], typed = "", at = 0, sure = true;
let listening = false, page: ((scan: EarlyScan) => void) | null = null;

/** Over a reload too, for the same page. */
function keep() {
  try {
    if (scans.length) sessionStorage.setItem(KEY, JSON.stringify({ path: window.location.pathname, scans }));
    else sessionStorage.removeItem(KEY);
  } catch { /* a browser that keeps nothing still has them here */ }
}
function kept(): EarlyScan[] {
  try {
    const last = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as { path: string; scans: EarlyScan[] } | null;
    return last?.path === window.location.pathname ? last.scans : [];
  } catch {
    return [];
  }
}

function stop() {
  window.removeEventListener("keydown", onKey, true);
  listening = false;
  typed = "";
}

function onKey(e: KeyboardEvent) {
  if (!counting()) return stop();
  if ((e.target as HTMLElement | null)?.closest?.("input, textarea, select, [contenteditable=true]")) return;
  const now = e.timeStamp;
  if (now - at > FORGET_MS) typed = "";
  if (page && !typed) return stop(); // the page is up and no code is half read: it hears this key itself
  if (e.key !== "Enter") {
    if (e.key.length !== 1 || e.ctrlKey || e.metaKey || e.altKey) return;
    sure = typed ? sure && now - at <= PAUSE_MS : true;
    typed += e.key;
    at = now;
    if (page) e.stopImmediatePropagation();
    return;
  }
  const scan = { code: asCode(typed), sure: sure && now - at <= PAUSE_MS };
  typed = "";
  if (scan.code.length < 3) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  if (page) return page(scan);
  sound.scan();
  scans.push(scan);
  keep();
}

/** From now on, on a counting page, until the page takes over. */
export function hearEarlyScans() {
  if (listening || page || !counting()) return;
  if (!scans.length) scans = kept();
  listening = true;
  window.addEventListener("keydown", onKey, true);
}

/** Gives the page what was scanned before it, and the rest of a code that is half read. Returns its undoing. */
export function takeEarlyScans(give: (scan: EarlyScan) => void) {
  if (!scans.length) scans = kept();
  const before = scans;
  scans = [];
  page = give;
  if (before.length) keep();
  before.forEach(give);
  if (!typed) stop();
  return () => { page = null; };
}
