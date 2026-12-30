// What places a count in time when this device's clock can't be trusted: it may be hours off, and be put right before
// the count is sent. The server reads it (inventory/stocktake/clock.py).
import { newLocalId } from "@app/lib/offline";

export interface Stamp {
  /** By this device's clock. */
  counted_at: string;
  /** Goes up with every count on this device, whatever its clock does. */
  order?: number;
  /** The page it was counted on, and that page's own timer then: it runs on when the clock is changed. */
  page?: string;
  timer?: number;
  /** The last time the server said before it, and this device's clock at that moment. */
  heard_at?: string;
  heard_by?: string;
}

const PAGE = newLocalId();
const HEARD = "mizan.stocktake.heard", ORDER = "mizan.stocktake.order";
let last: Pick<Stamp, "heard_at" | "heard_by"> = {}, order = 0;

function read<T>(key: string, or: T): T {
  try {
    return (JSON.parse(localStorage.getItem(key) ?? "null") as T | null) ?? or;
  } catch {
    return or;
  }
}
function write(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch { /* a private window: known until the page is closed */ }
}

/** An answer of the server said its time. Kept for a count made after a reload with no connection. */
export function heard(now: string | undefined): void {
  if (!now) return;
  last = { heard_at: now, heard_by: new Date().toISOString() };
  write(HEARD, last);
}

export function stamp(): Stamp {
  order = Math.max(order, read(ORDER, 0)) + 1;
  write(ORDER, order);
  if (!last.heard_at) last = read(HEARD, {});
  return { counted_at: new Date().toISOString(), order, page: PAGE, timer: performance.now(), ...last };
}

/** Seconds since it was counted, without the clock. Unknown once the page was reloaded. */
export const age = (s: Stamp): number | undefined =>
  s.page === PAGE && s.timer !== undefined ? Math.max(0, performance.now() - s.timer) / 1000 : undefined;

/** Those kept before there was an order go first, by their times. */
export const inOrder = (a: Stamp, b: Stamp): number => (a.order ?? 0) - (b.order ?? 0) || a.counted_at.localeCompare(b.counted_at);
