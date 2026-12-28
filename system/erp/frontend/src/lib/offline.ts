/**
 * Sales the till saved on the device because the server couldn't be reached.
 *
 * Every sale carries `local_id`, a UUID made on the device before the first attempt and kept across
 * retries and the queue: the server records a sale sent twice with the same local_id once (SAL-2), so
 * sending again after a lost answer never sells twice. That holds per cashier, so a sale is only ever
 * sent by the user who made it.
 */
import { ApiError, isUnreachable } from "@/lib/api";
import { idb, SALE_QUEUE } from "./deviceStore";

/** waiting: will be sent. failed: the server answered no; it stays, with why, until someone acts. */
export type QueueStatus = "waiting" | "failed";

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
  /** It was sold in a shift, and the cashier has none open to put it in. */
  needs_shift?: boolean;
  in_shift?: boolean;
  user_id?: string;
  user_name?: string;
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

export async function enqueueSale(sale: Pick<QueuedSale, "payload" | "in_shift" | "user_id" | "user_name" | "summary">): Promise<QueuedSale> {
  const entry: QueuedSale = {
    ...sale,
    id: `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    payload: withLocalId(sale.payload),
    savedAt: new Date().toISOString(),
    status: "waiting",
  };
  await idb(SALE_QUEUE, "readwrite", (s) => s.add(entry));
  return entry;
}

/** Everything on the device, oldest first, whoever sold it. */
export async function listQueue(): Promise<QueuedSale[]> {
  const all = await idb<QueuedSale[]>(SALE_QUEUE, "readonly", (s) => s.getAll());
  return (all ?? []).sort((a, b) => a.savedAt.localeCompare(b.savedAt));
}

export const updateSale = (sale: QueuedSale) => idb<void>(SALE_QUEUE, "readwrite", (s) => s.put(sale));
export const removeSale = (id: string) => idb<void>(SALE_QUEUE, "readwrite", (s) => s.delete(id));

export interface SendIo {
  post: (payload: SalePayload) => Promise<unknown>;
  /** The user's open shift in a branch, or null. */
  currentShift: (warehouseId: string) => Promise<{ id: string } | null>;
  save: (sale: QueuedSale) => Promise<void>;
  remove: (id: string) => Promise<void>;
}

/** Send `sales` in order. Stops, leaving the rest waiting, when the server can't be reached, the
 * session has ended or it asks to slow down. */
export async function sendSales(sales: QueuedSale[], io: SendIo): Promise<{ sent: number; failed: number; stopped: unknown | null }> {
  const shifts = new Map<string, { id: string } | null>();
  let sent = 0;
  let failed = 0;
  for (const sale of sales) {
    const wh = sale.payload.warehouse_id;
    try {
      if (sale.in_shift && !shifts.has(wh)) shifts.set(wh, await io.currentShift(wh));
      const open = sale.in_shift ? shifts.get(wh) : undefined;
      // Its shift may have closed since: it goes into the one open now. If the server already has it,
      // it is found by its local_id and stays where it was recorded.
      await io.post(open ? { ...sale.payload, shift_id: open.id } : sale.payload);
      sent++;
      await io.remove(sale.id);
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (isUnreachable(e) || status === 401 || status === 429) return { sent, failed, stopped: e };
      const error = e instanceof Error ? e.message : String(e);
      if (status >= 500) await io.save({ ...sale, status: "waiting", error, needs_shift: false }); // the server's own fault: again next time
      else if (sale.in_shift && shifts.get(wh) === null) await io.save({ ...sale, status: "waiting", error: undefined, needs_shift: true });
      else {
        failed++;
        await io.save({ ...sale, status: "failed", error, needs_shift: false });
      }
    }
  }
  return { sent, failed, stopped: null };
}
