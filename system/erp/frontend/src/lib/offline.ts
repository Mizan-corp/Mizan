/**
 * The till's sales on the device. Each one is written here before its request goes out, and leaves only
 * when the server has answered and the cashier has seen what it said: a page that reloads, or a
 * browser that closes, while the request is out loses nothing (`recordSale`). Those the server couldn't
 * be reached for stay until they are sent (`sendSales`).
 *
 * Every sale carries `local_id`, a UUID made on the device before the first attempt and kept across
 * retries and the queue: the server records a sale sent twice with the same local_id once (SAL-2), so
 * sending again after a lost answer never sells twice. That holds per cashier, so a sale is only ever
 * sent by the user who made it.
 */
import { ApiError, isUnreachable } from "@/lib/api";
import { errorWords } from "@/lib/errorWords";
import { D } from "@/lib/format";
import { type Before, recordedBefore, type SaleResult, type Sent } from "./alreadyRecorded";
import { change, idb, SALE_QUEUE } from "./deviceStore";

/** waiting: will be sent. failed: the server answered no; it stays, with why, until someone acts.
 * recorded: the server has it, and the cashier hasn't seen that yet, or that it isn't as it was kept (`before`). */
export type QueueStatus = "waiting" | "failed" | "recorded";

/** What the till shows of a sale the server recorded. */
export interface RecordedSale { id: string; invoice_number: string }

export interface SalePayload {
  local_id: string;
  warehouse_id: string;
  shift_id: string | null;
  [field: string]: unknown;
}

export interface QueuedSale {
  id: string;
  payload: SalePayload;
  savedAt: string;
  status: QueueStatus;
  /** Why the server refused it, or why it is still waiting. */
  error?: string;
  /** The same in English, when the server said it in both. */
  error_en?: string;
  /** It was sold in a shift, and the cashier has none open to put it in. */
  needs_shift?: boolean;
  /** The plan ended before it could be taken: it is sent once the plan is renewed. */
  needs_renewal?: boolean;
  in_shift?: boolean;
  user_id?: string;
  user_name?: string;
  /** The cashier hasn't seen what became of it: from before its request until the till says so. */
  unfinished?: boolean;
  /** When its request went out from the till, while no answer has come. */
  sending_since?: number;
  recorded?: RecordedSale & { before?: Before };
  /** What its temporary receipt says (pos/temporaryReceipt.ts). */
  receipt?: unknown;
  /** The till's cart, to put back if the server refuses a sale whose page is gone. */
  bill?: unknown;
  /** What the list shows; the payload alone has no names. */
  summary?: { total: string; cash: string; customer: string | null; lines: { name: string; qty: string; unit: string }[] };
}

/** A random UUID (v4) for a sale's local_id; also where crypto.randomUUID is missing (plain HTTP). */
export function newLocalId(): string {
  const c = globalThis.crypto;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  const b = new Uint8Array(16);
  if (c && typeof c.getRandomValues === "function") c.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** The payload with a local_id (its own if it has one: the key must stay the same). */
export function withLocalId<T>(payload: T): T & { local_id: string } {
  const p = (payload ?? {}) as T & { local_id?: string };
  return { ...p, local_id: p.local_id || newLocalId() };
}

export type NewSale = Pick<QueuedSale, "payload" | "in_shift" | "user_id" | "user_name" | "summary" | "receipt" | "bill">;

/** Its local_id is its key here too: the same sale is never on the device twice. */
const entry = (sale: NewSale): QueuedSale => {
  const payload = withLocalId(sale.payload);
  return { ...sale, id: payload.local_id, payload, savedAt: new Date().toISOString(), status: "waiting", unfinished: true };
};

/** Everything on the device, oldest first, whoever sold it. */
export async function listQueue(): Promise<QueuedSale[]> {
  const all = await idb<QueuedSale[]>(SALE_QUEUE, "readonly", (s) => s.getAll());
  return (all ?? []).sort((a, b) => a.savedAt.localeCompare(b.savedAt));
}

export const getSale = (id: string) => idb<QueuedSale | undefined>(SALE_QUEUE, "readonly", (s) => s.get(id));
export const putSale = (sale: QueuedSale) => idb<void>(SALE_QUEUE, "readwrite", (s) => s.put(sale));
export const removeSale = (id: string) => idb<void>(SALE_QUEUE, "readwrite", (s) => s.delete(id));
export const changeSale = (id: string, next: (s: QueuedSale) => QueuedSale | undefined) => change<QueuedSale>(SALE_QUEUE, id, next);

// ── One sender per sale ───────────────────────────────────────────────────────────────────────

/** Longer than a till's request may take. */
const SENDING_MS = 15_000;
const lockName = (localId: string) => `mizan-sale:${localId}`;
const locks = () => (typeof navigator === "undefined" ? undefined : navigator.locks);
const here = new Set<string>();

/** Does `work` while no one else on this device is sending this sale, neither this page nor another
 * tab; null when someone is. The browser lets go of a page's hold when the page goes away. */
export async function alone<T>(localId: string, work: () => Promise<T>): Promise<T | null> {
  if (here.has(localId)) return null;
  here.add(localId);
  let answered = false;
  try {
    const l = locks();
    if (!l) return await work();
    return await l.request(lockName(localId), { ifAvailable: true }, (held) => { answered = true; return held ? work() : null; });
  } catch (e) {
    if (answered) throw e;
    return await work(); // the browser gives this page no locks
  } finally {
    here.delete(localId);
  }
}

/** The sales being sent now, by any tab. */
export async function beingSent(): Promise<Set<string>> {
  const held = (await locks()?.query().catch(() => undefined))?.held ?? [];
  return new Set([...here, ...held.map((l) => l.name ?? "").filter((n) => n.startsWith(lockName(""))).map((n) => n.slice(lockName("").length))]);
}

/** Calls `then` once no one is sending this sale any more: its page was answered, or went away. */
export function whenReleased(localId: string, then: () => void): void {
  void locks()?.request(lockName(localId), () => undefined).then(then, () => undefined);
}

/** Without locks (plain HTTP) another tab can't tell whether the page that sent it is still there: it
 * waits out the time its request may take. */
const maybeOut = (s: QueuedSale) => !locks() && !!s.sending_since && Date.now() - s.sending_since < SENDING_MS;

// ── Recording a sale ──────────────────────────────────────────────────────────────────────────

/** A definite no from the server, about this sale: not a lost answer, a fault of its own, an ended
 * session or a request to slow down, after which the sale may be recorded or may still be. */
export const isRefusal = (e: unknown): boolean =>
  e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 408, 425, 429].includes(e.status);

/** The device couldn't keep the sale; `sent`: its request went out, and no one knows what became of it. */
export class NotKept extends Error {
  constructor(readonly sent: boolean) { super("not kept"); }
}

export interface RecordIo<R extends RecordedSale> {
  put: (sale: QueuedSale) => Promise<void>;
  change: (id: string, next: (s: QueuedSale) => QueuedSale | undefined) => Promise<unknown>;
  post: () => Promise<R>;
  /** The device can't keep it, and its request goes out all the same. */
  notKept: () => void;
}
export type Recording<R> = { id: string; recorded: R } | { id: string; kept: true; why?: unknown };

/** A sale at the till: kept on the device, then sent, unless there is no connection (`online`). It ends in
 * a recorded sale, one kept to be sent later, or an error that leaves nothing behind (a refusal). The
 * entry stays `unfinished` until `seenSale`, so a page that goes away at any point leaves it to be found. */
export async function recordSale<R extends RecordedSale>(sale: NewSale, online: boolean, io: RecordIo<R>): Promise<Recording<R>> {
  const mine = entry(sale);
  const id = mine.id;
  const out = await alone(id, async (): Promise<Recording<R>> => {
    const kept = await io.put({ ...mine, sending_since: online ? Date.now() : undefined }).then(() => true, () => false);
    if (!kept) {
      if (!online) throw new NotKept(false);
      io.notKept();
    }
    if (!online) return { id, kept: true };
    try {
      const recorded = await io.post();
      // If this can't be written it is sent again, and the server answers with the same invoice.
      await io.change(id, (s) => ({ ...s, status: "recorded", recorded: { id: recorded.id, invoice_number: recorded.invoice_number } })).catch(() => undefined);
      return { id, recorded };
    } catch (e) {
      if (isRefusal(e)) {
        await io.change(id, () => undefined).catch(() => undefined);
        throw e;
      }
      if (!kept) throw new NotKept(true);
      await io.change(id, (s) => ({ ...s, sending_since: undefined })).catch(() => undefined);
      return { id, kept: true, why: e };
    }
  });
  return out ?? { id, kept: true };
}

/** The cashier has seen what became of it: a recorded sale leaves the device, any other waits its turn. */
export const seenSale = (id: string) => changeSale(id, (s) => (s.status === "recorded" ? undefined : { ...s, unfinished: undefined }));

/** Takes a refused sale off the device to put it back in the cart; undefined if another tab already did. */
export async function takeBack(id: string): Promise<QueuedSale | undefined> {
  const was = await changeSale(id, (s) => (s.status === "failed" ? undefined : s));
  return was?.status === "failed" ? was : undefined;
}

// ── Sending what was kept ─────────────────────────────────────────────────────────────────────

/** The payload as it is sent, with how long ago it was sold: the server takes a sale from before the plan's end
 * after it. An age, not a time, so a wrong clock on the device doesn't matter. */
export const withAge = (sale: QueuedSale, now = Date.now()): SalePayload =>
  ({ ...sale.payload, saved_seconds_ago: Math.max(0, Math.floor((now - Date.parse(sale.savedAt)) / 1000)) });

export interface SendIo {
  post: (payload: SalePayload) => Promise<SaleResult>;
  /** The user's open shift in a branch, or null. */
  currentShift: (warehouseId: string) => Promise<{ id: string } | null>;
  /** Whether the workspace's plan has ended. */
  planEnded: () => Promise<boolean>;
  get: (id: string) => Promise<QueuedSale | undefined>;
  change: (id: string, next: (s: QueuedSale) => QueuedSale | undefined) => Promise<unknown>;
}
/** `sent` and `failed` are of the sales the cashier had left waiting; the till itself tells of an
 * unfinished one. `skipped`: being sent by someone else. */
export interface Sending { sent: number; failed: number; finished: number; skipped: number; stopped: unknown | null }

/** Send `sales` in order. Stops, leaving the rest waiting, when the server can't be reached, the
 * session has ended or it asks to slow down. */
export async function sendSales(sales: QueuedSale[], io: SendIo): Promise<Sending> {
  const shifts = new Map<string, { id: string } | null>();
  const done: Sending = { sent: 0, failed: 0, finished: 0, skipped: 0, stopped: null };
  const count = (sale: QueuedSale, as: "sent" | "failed") => { done[sale.unfinished ? "finished" : as]++; };
  for (const { id, payload } of sales) {
    const ran = await alone(payload.local_id, async () => {
      // As it is now: the till may have finished with it since the list was read.
      const sale = await io.get(id);
      if (sale?.status !== "waiting") return true;
      if (maybeOut(sale)) return false;
      const wh = sale.payload.warehouse_id;
      try {
        if (sale.in_shift && !shifts.has(wh)) shifts.set(wh, await io.currentShift(wh));
        const open = sale.in_shift ? shifts.get(wh) : undefined;
        // It says when and in which shift it was sold; a shift opened on this device got its id since.
        // If the server already has it, it is found by its local_id and stays as it was recorded.
        const got = await io.post({
          created_at: sale.savedAt, ...withAge(sale), shift_id: sale.payload.shift_id ?? open?.id ?? null });
        count(sale, "sent");
        // Recorded before and paid another way: it stays, for the cashier to see, as his drawer may be out by it.
        const before = sale.summary && recordedBefore(sale.payload as unknown as Sent, D(sale.summary.total), got);
        await io.change(id, (s) => (s.unfinished || before
          ? { ...s, status: "recorded", recorded: { id: got.id, invoice_number: got.invoice_number, ...(before && { before }) }, error: undefined, error_en: undefined } : undefined));
      } catch (e) {
        // Kept in both languages: whoever opens the till later may read the other one.
        const answered = e instanceof ApiError && e.body !== undefined;
        const error = answered ? errorWords(e.status, e.body, false) : e instanceof Error ? e.message : String(e);
        const error_en = answered ? errorWords(e.status, e.body, true) : undefined;
        const again = (over: Partial<QueuedSale>) => io.change(id, (s) => ({ ...s, status: "waiting", ...over }));
        if (!isRefusal(e)) {
          // The server's own fault: again next time.
          if (e instanceof ApiError && e.status >= 500 && !isUnreachable(e)) await again({ error, error_en, needs_shift: false });
          else done.stopped = e;
        } else if ((e as ApiError).status === 403 && (await io.planEnded())) await again({ error, error_en, needs_shift: false, needs_renewal: true });
        else if (sale.in_shift && shifts.get(wh) === null) await again({ error: undefined, error_en: undefined, needs_shift: true, needs_renewal: false });
        else {
          count(sale, "failed");
          await io.change(id, (s) => ({ ...s, status: "failed", error, error_en, needs_shift: false, needs_renewal: false }));
        }
      }
      return true;
    });
    if (!ran) done.skipped++;
    if (done.stopped) break;
  }
  return done;
}
